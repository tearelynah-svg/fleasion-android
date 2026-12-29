//! Phase 2a probe: explicit HTTP CONNECT proxy with a passive TLS 1.3 splice.
//!
//! For selected Roblox hosts, the proxy recovers the connection's TLS secrets
//! from the Roblox process (`libfleasion` keyscan), decrypts both directions
//! of application data for logging, and forwards every byte unchanged.
//!
//! Usage: splice_probe [--port 8899] [--hosts host1,host2] [--out DIR]
//! Run as root while Roblox is open; point Android's global http_proxy at it.

use std::io::{self, Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::num::NonZeroUsize;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use libfleasion::keyscan::{
    AndroidScanner, Lookup, ProcMemory, Secrets, StopToken, Target, procfs,
};
use libfleasion::tls::{
    ClientHello, DecryptedRecord, HandshakeMessages, RecordCipher, ServerHello, TrafficKeys,
    CONTENT_APPLICATION, CONTENT_HANDSHAKE, MAX_CIPHERTEXT,
};

const CONTENT_HANDSHAKE_MSG: u8 = 22;
const KIND_CLIENT_HELLO: u8 = 1;
const KIND_SERVER_HELLO: u8 = 2;
const KIND_KEY_UPDATE: u8 = 24;
const HTTP2_PREFACE: &[u8] = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n";
const MAX_CAPTURE: usize = 512 * 1024;
const MAX_PENDING: usize = 4 * 1024 * 1024;
const KEY_WAIT: Duration = Duration::from_secs(8);

static NEXT_ID: AtomicUsize = AtomicUsize::new(1);

struct Config {
    port: u16,
    hosts: Vec<String>,
    out_dir: PathBuf,
}

#[derive(Clone)]
struct Tls13Secrets {
    client_handshake: Vec<u8>,
    server_handshake: Vec<u8>,
    client_traffic: Vec<u8>,
    server_traffic: Vec<u8>,
}

enum KeyState {
    Pending,
    Ready(Tls13Secrets),
    Failed,
}

type SharedKeys = Arc<Mutex<KeyState>>;

#[derive(Default)]
struct Capture {
    host: String,
    client: Vec<u8>,
    server: Vec<u8>,
    client_records: usize,
    server_records: usize,
    client_bytes: u64,
    server_bytes: u64,
    client_preview: bool,
    server_preview: bool,
    client_preface: bool,
}

struct DecryptState {
    handshake_keys: Option<TrafficKeys>,
    app_keys: Option<TrafficKeys>,
    app_started: bool,
    finished_seen: bool,
    failed: bool,
    post_handshake: HandshakeMessages,
}

#[derive(Clone, Copy)]
enum Side {
    Client,
    Server,
}

fn parse_args() -> Config {
    let mut port = 8899u16;
    let mut hosts = vec![
        "assetdelivery.roblox.com".to_string(),
        "fts.rbxcdn.com".to_string(),
        "contentdelivery.roblox.com".to_string(),
    ];
    let mut out_dir = PathBuf::from("/data/local/tmp/fl_splice");
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--port" => {
                if let Some(value) = args.next().and_then(|value| value.parse::<u16>().ok()) {
                    port = value;
                }
            }
            "--hosts" => {
                if let Some(value) = args.next() {
                    let parsed: Vec<String> = value
                        .split(',')
                        .map(|host| host.trim().to_ascii_lowercase())
                        .filter(|host| !host.is_empty())
                        .collect();
                    if !parsed.is_empty() {
                        hosts = parsed;
                    }
                }
            }
            "--out" => {
                if let Some(value) = args.next() {
                    out_dir = PathBuf::from(value);
                }
            }
            other => {
                if let Ok(value) = other.parse::<u16>() {
                    port = value;
                }
            }
        }
    }
    Config {
        port,
        hosts,
        out_dir,
    }
}

fn main() {
    let config = Arc::new(parse_args());
    let _ = std::fs::create_dir_all(&config.out_dir);
    let listener = match TcpListener::bind(("127.0.0.1", config.port)) {
        Ok(listener) => listener,
        Err(error) => {
            eprintln!("[splice] bind 127.0.0.1:{} failed: {error}", config.port);
            std::process::exit(1);
        }
    };
    println!(
        "[splice] listening 127.0.0.1:{} hosts={:?} out={}",
        config.port,
        config.hosts,
        config.out_dir.display()
    );
    for stream in listener.incoming() {
        let client = match stream {
            Ok(client) => client,
            Err(_) => continue,
        };
        let config = config.clone();
        let id = NEXT_ID.fetch_add(1, Ordering::Relaxed);
        thread::spawn(move || {
            handle_connection(client, config, id);
        });
    }
}

fn handle_connection(mut client: TcpStream, config: Arc<Config>, id: usize) {
    let _ = client.set_nodelay(true);
    let _ = client.set_read_timeout(Some(Duration::from_secs(15)));
    let (host, port) = match read_connect_request(&mut client) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("[proxy] bad CONNECT: {error}");
            return;
        }
    };
    let target = config.hosts.iter().any(|candidate| candidate == &host);
    let mut upstream = match TcpStream::connect((host.as_str(), port)) {
        Ok(stream) => stream,
        Err(error) => {
            eprintln!("[proxy] connect {host}:{port} failed: {error}");
            let _ = client.write_all(b"HTTP/1.1 502 Bad Gateway\r\n\r\n");
            return;
        }
    };
    let _ = upstream.set_nodelay(true);
    if client
        .write_all(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        .is_err()
    {
        return;
    }
    if !target {
        blind_tunnel(client, upstream);
        return;
    }

    println!("[splice] CONNECT {host}:{port} id={id}");
    let client_hello = match read_client_hello(&mut client, &mut upstream) {
        Ok(hello) => hello,
        Err(error) => {
            eprintln!("[splice] {host} ClientHello failed: {error}");
            blind_tunnel(client, upstream);
            return;
        }
    };
    let server_hello = match read_server_hello(&mut upstream, &mut client) {
        Ok(hello) => hello,
        Err(error) => {
            eprintln!("[splice] {host} ServerHello failed: {error}");
            blind_tunnel(client, upstream);
            return;
        }
    };
    println!(
        "[splice] {host} handshake cipher=0x{:04x} client_random={}",
        server_hello.cipher,
        hex(&client_hello.random)
    );

    let _ = client.set_read_timeout(None);
    let shared_keys: SharedKeys = Arc::new(Mutex::new(KeyState::Pending));
    let done = Arc::new(AtomicBool::new(false));
    let scanner_keys = shared_keys.clone();
    let scanner_done = done.clone();
    let scanner_host = host.clone();
    let client_random = client_hello.random;
    let cipher = server_hello.cipher;
    let key_thread = thread::spawn(move || {
        scan_loop(scanner_host, client_random, scanner_keys, scanner_done);
    });

    let client_reader = match client.try_clone() {
        Ok(stream) => stream,
        Err(error) => {
            eprintln!("[splice] {host} clone client failed: {error}");
            done.store(true, Ordering::Relaxed);
            return;
        }
    };
    let upstream_writer = match upstream.try_clone() {
        Ok(stream) => stream,
        Err(error) => {
            eprintln!("[splice] {host} clone upstream failed: {error}");
            done.store(true, Ordering::Relaxed);
            return;
        }
    };

    let capture = Arc::new(Mutex::new(Capture {
        host: host.clone(),
        ..Default::default()
    }));
    let server_keys = shared_keys.clone();
    let server_capture = capture.clone();
    let server_thread = thread::spawn(move || {
        relay_server(upstream, client, cipher, server_keys, server_capture);
    });
    let client_keys = shared_keys.clone();
    let client_capture = capture.clone();
    let client_thread = thread::spawn(move || {
        relay_client(
            client_reader,
            upstream_writer,
            cipher,
            client_keys,
            client_capture,
        );
    });

    let _ = server_thread.join();
    let _ = client_thread.join();
    done.store(true, Ordering::Relaxed);
    let _ = key_thread.join();
    write_capture(&config.out_dir, id, &capture);
}

fn read_connect_request(stream: &mut TcpStream) -> io::Result<(String, u16)> {
    let mut buffer = Vec::new();
    let mut chunk = [0u8; 1024];
    loop {
        let read = stream.read(&mut chunk)?;
        if read == 0 {
            return Err(io::Error::new(
                io::ErrorKind::UnexpectedEof,
                "client closed before CONNECT",
            ));
        }
        buffer.extend_from_slice(&chunk[..read]);
        if buffer.windows(4).any(|window| window == b"\r\n\r\n") {
            break;
        }
        if buffer.len() > 65536 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "CONNECT header too large",
            ));
        }
    }
    let text = String::from_utf8_lossy(&buffer);
    let line = text.lines().next().unwrap_or_default();
    let mut parts = line.split_whitespace();
    let method = parts.next().unwrap_or_default();
    let target = parts.next().unwrap_or_default();
    if method != "CONNECT" {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "only CONNECT is supported",
        ));
    }
    let (host, port) = match target.rsplit_once(':') {
        Some((host, port)) => (
            host.trim_matches(|c| c == '[' || c == ']').to_ascii_lowercase(),
            port.parse::<u16>().unwrap_or(443),
        ),
        None => (
            target.trim_matches(|c| c == '[' || c == ']').to_ascii_lowercase(),
            443,
        ),
    };
    if host.is_empty() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "empty CONNECT host",
        ));
    }
    Ok((host, port))
}

fn read_exact(stream: &mut TcpStream, buffer: &mut [u8]) -> io::Result<()> {
    let mut offset = 0;
    while offset < buffer.len() {
        match stream.read(&mut buffer[offset..]) {
            Ok(0) => {
                return Err(io::Error::new(
                    io::ErrorKind::UnexpectedEof,
                    "unexpected end of stream",
                ));
            }
            Ok(read) => offset += read,
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
            Err(error) => return Err(error),
        }
    }
    Ok(())
}

fn read_record(stream: &mut TcpStream) -> io::Result<Vec<u8>> {
    let mut header = [0u8; 5];
    read_exact(stream, &mut header)?;
    let length = usize::from(u16::from_be_bytes([header[3], header[4]]));
    if length > MAX_CIPHERTEXT {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "TLS record too large",
        ));
    }
    let mut record = vec![0u8; 5 + length];
    record[..5].copy_from_slice(&header);
    read_exact(stream, &mut record[5..])?;
    Ok(record)
}

fn read_client_hello(
    client: &mut TcpStream,
    upstream: &mut TcpStream,
) -> Result<ClientHello, String> {
    let mut messages = HandshakeMessages::new();
    loop {
        let record = read_record(client).map_err(|error| format!("client record: {error}"))?;
        if record[0] != CONTENT_HANDSHAKE_MSG {
            return Err("client did not start with a TLS handshake record".to_string());
        }
        upstream
            .write_all(&record)
            .map_err(|error| format!("upstream write: {error}"))?;
        let parsed = messages
            .feed(&record[5..])
            .map_err(|error| format!("client handshake parse: {error}"))?;
        for message in parsed {
            if message.kind == KIND_CLIENT_HELLO {
                return ClientHello::parse(&message.body)
                    .map_err(|error| format!("ClientHello: {error}"));
            }
        }
    }
}

fn read_server_hello(
    upstream: &mut TcpStream,
    client: &mut TcpStream,
) -> Result<ServerHello, String> {
    let mut messages = HandshakeMessages::new();
    loop {
        let record = read_record(upstream).map_err(|error| format!("server record: {error}"))?;
        client
            .write_all(&record)
            .map_err(|error| format!("client write: {error}"))?;
        if record[0] != CONTENT_HANDSHAKE_MSG {
            continue;
        }
        let parsed = messages
            .feed(&record[5..])
            .map_err(|error| format!("server handshake parse: {error}"))?;
        for message in parsed {
            if message.kind == KIND_SERVER_HELLO {
                return ServerHello::parse(&message.body)
                    .map_err(|error| format!("ServerHello: {error}"));
            }
        }
    }
}

fn scan_loop(host: String, client_random: [u8; 32], keys: SharedKeys, done: Arc<AtomicBool>) {
    let deadline = Instant::now() + KEY_WAIT;
    let mut last_error = String::new();
    loop {
        if done.load(Ordering::Relaxed) {
            return;
        }
        if Instant::now() > deadline {
            break;
        }
        match scan_for(client_random) {
            Ok(Some(Secrets::Tls13 {
                client_handshake,
                server_handshake,
                client_traffic,
                server_traffic,
                ..
            })) => {
                let secrets = Tls13Secrets {
                    client_handshake,
                    server_handshake,
                    client_traffic,
                    server_traffic,
                };
                let mut state = keys.lock().unwrap_or_else(|error| error.into_inner());
                *state = KeyState::Ready(secrets);
                println!("[splice] {host} keys found for {}", hex(&client_random));
                return;
            }
            Ok(Some(Secrets::Tls12 { .. })) => {
                last_error = "TLS 1.2 secrets (not supported in phase 2a)".to_string();
                break;
            }
            Ok(None) => {
                last_error = "no secrets yet".to_string();
                thread::sleep(Duration::from_millis(60));
            }
            Err(error) => {
                last_error = error;
                thread::sleep(Duration::from_millis(150));
            }
        }
    }
    if !done.load(Ordering::Relaxed) {
        println!("[splice] {host} keys unavailable: {last_error}");
    }
    let mut state = keys.lock().unwrap_or_else(|error| error.into_inner());
    *state = KeyState::Failed;
}

fn scan_for(client_random: [u8; 32]) -> Result<Option<Secrets>, String> {
    let pid = find_roblox_pid().ok_or_else(|| "Roblox process not found".to_string())?;
    let maps = procfs::ProcDir::for_pid(pid).maps();
    if maps.is_empty() {
        return Err(format!("empty maps for pid {pid}"));
    }
    let regions = procfs::android_regions(&maps);
    if regions.is_empty() {
        return Ok(None);
    }
    let module = procfs::android_module(&maps);
    let memory =
        ProcMemory::open(pid, true).map_err(|error| format!("open /proc/{pid}/mem: {error}"))?;
    let stop = StopToken::new();
    let mut lookup = Lookup::new(Target::client_random(client_random), &stop);
    if let Some(threads) = NonZeroUsize::new(4) {
        lookup = lookup.with_threads(threads);
    }
    let found = AndroidScanner::default().scan(&memory, &regions, module, &lookup);
    Ok(found.get(&client_random).cloned())
}

fn find_roblox_pid() -> Option<u32> {
    let mut best: Option<(u32, u64)> = None;
    let entries = std::fs::read_dir("/proc").ok()?;
    for entry in entries.flatten() {
        let pid: u32 = match entry.file_name().to_string_lossy().parse() {
            Ok(pid) => pid,
            Err(_) => continue,
        };
        let cmdline = std::fs::read(format!("/proc/{pid}/cmdline")).unwrap_or_default();
        if !String::from_utf8_lossy(&cmdline).contains("com.roblox.client") {
            continue;
        }
        let maps = std::fs::read_to_string(format!("/proc/{pid}/maps")).unwrap_or_default();
        let score = score_libroblox(&maps);
        if score == 0 {
            continue;
        }
        if best.map_or(true, |(_, best_score)| score > best_score) {
            best = Some((pid, score));
        }
    }
    return best.map(|(pid, _)| pid);
}

fn score_libroblox(maps: &str) -> u64 {
    return maps
        .lines()
        .filter(|line| line.to_lowercase().contains("libroblox"))
        .filter_map(|line| {
            let range = line.split_whitespace().next()?;
            let (start, end) = range.split_once('-')?;
            let start = u64::from_str_radix(start, 16).ok()?;
            let end = u64::from_str_radix(end, 16).ok()?;
            return Some(end.saturating_sub(start));
        })
        .sum();
}

fn local_state(cipher: u16, secrets: &Tls13Secrets, side: Side) -> DecryptState {
    let (handshake_secret, app_secret) = match side {
        Side::Server => (&secrets.server_handshake, &secrets.server_traffic),
        Side::Client => (&secrets.client_handshake, &secrets.client_traffic),
    };
    let handshake_keys = TrafficKeys::new(handshake_secret, cipher).ok();
    let app_keys = TrafficKeys::new(app_secret, cipher).ok();
    let failed = app_keys.is_none() || (matches!(side, Side::Server) && handshake_keys.is_none());
    DecryptState {
        handshake_keys,
        app_keys,
        app_started: false,
        finished_seen: false,
        failed,
        post_handshake: HandshakeMessages::new(),
    }
}

fn relay_server(
    mut upstream: TcpStream,
    mut client: TcpStream,
    cipher: u16,
    keys: SharedKeys,
    capture: Arc<Mutex<Capture>>,
) {
    let mut state: Option<DecryptState> = None;
    let mut pending: Vec<Vec<u8>> = Vec::new();
    let mut pending_bytes = 0usize;
    let mut local_failed = false;
    loop {
        let record = match read_record(&mut upstream) {
            Ok(record) => record,
            Err(_) => break,
        };
        if client.write_all(&record).is_err() {
            break;
        }
        if record[0] != CONTENT_APPLICATION || local_failed {
            continue;
        }
        if state.is_none() {
            let ready = {
                let guard = keys.lock().unwrap_or_else(|error| error.into_inner());
                match &*guard {
                    KeyState::Pending => None,
                    KeyState::Failed => Some(None),
                    KeyState::Ready(secrets) => Some(Some(secrets.clone())),
                }
            };
            match ready {
                None => {
                    if pending_bytes + record.len() > MAX_PENDING {
                        local_failed = true;
                        pending.clear();
                    } else {
                        pending_bytes += record.len();
                        pending.push(record);
                    }
                    continue;
                }
                Some(None) => {
                    local_failed = true;
                    pending.clear();
                    continue;
                }
                Some(Some(secrets)) => {
                    state = Some(local_state(cipher, &secrets, Side::Server));
                    for buffered in pending.drain(..) {
                        decrypt_record_server(&mut state, &buffered, &capture);
                    }
                }
            }
        }
        decrypt_record_server(&mut state, &record, &capture);
    }
    let _ = client.shutdown(Shutdown::Both);
    let _ = upstream.shutdown(Shutdown::Both);
}

fn decrypt_record_server(
    state: &mut Option<DecryptState>,
    record: &[u8],
    capture: &Arc<Mutex<Capture>>,
) {
    let Some(state) = state.as_mut() else {
        return;
    };
    if state.failed {
        return;
    }
    if state.app_started {
        match state.app_keys.as_mut().unwrap().decrypt(record) {
            Ok(decoded) => {
                handle_decrypted(Side::Server, decoded, capture, state);
            }
            Err(_) => {
                state.failed = true;
            }
        }
        return;
    }
    match state.app_keys.as_mut().unwrap().decrypt(record) {
        Ok(decoded) => {
            state.app_started = true;
            handle_decrypted(Side::Server, decoded, capture, state);
        }
        Err(_) => {
            let Some(handshake_keys) = state.handshake_keys.as_mut() else {
                state.failed = true;
                return;
            };
            if handshake_keys.decrypt(record).is_err() {
                state.failed = true;
            }
        }
    }
}

fn relay_client(
    mut client: TcpStream,
    mut upstream: TcpStream,
    cipher: u16,
    keys: SharedKeys,
    capture: Arc<Mutex<Capture>>,
) {
    let mut state: Option<DecryptState> = None;
    let mut pending: Vec<Vec<u8>> = Vec::new();
    let mut pending_bytes = 0usize;
    let mut local_failed = false;
    loop {
        let record = match read_record(&mut client) {
            Ok(record) => record,
            Err(_) => break,
        };
        if upstream.write_all(&record).is_err() {
            break;
        }
        if record[0] != CONTENT_APPLICATION || local_failed {
            continue;
        }
        if state.is_none() {
            let ready = {
                let guard = keys.lock().unwrap_or_else(|error| error.into_inner());
                match &*guard {
                    KeyState::Pending => None,
                    KeyState::Failed => Some(None),
                    KeyState::Ready(secrets) => Some(Some(secrets.clone())),
                }
            };
            match ready {
                None => {
                    if pending_bytes + record.len() > MAX_PENDING {
                        local_failed = true;
                        pending.clear();
                    } else {
                        pending_bytes += record.len();
                        pending.push(record);
                    }
                    continue;
                }
                Some(None) => {
                    local_failed = true;
                    pending.clear();
                    continue;
                }
                Some(Some(secrets)) => {
                    state = Some(local_state(cipher, &secrets, Side::Client));
                    for buffered in pending.drain(..) {
                        decrypt_record_client(&mut state, &buffered, &capture);
                    }
                }
            }
        }
        decrypt_record_client(&mut state, &record, &capture);
    }
    let _ = client.shutdown(Shutdown::Both);
    let _ = upstream.shutdown(Shutdown::Both);
}

fn decrypt_record_client(
    state: &mut Option<DecryptState>,
    record: &[u8],
    capture: &Arc<Mutex<Capture>>,
) {
    let Some(state) = state.as_mut() else {
        return;
    };
    if state.failed {
        return;
    }
    if !state.finished_seen {
        // The first client application-data record is the encrypted Finished.
        state.finished_seen = true;
        return;
    }
    match state.app_keys.as_mut().unwrap().decrypt(record) {
        Ok(decoded) => {
            handle_decrypted(Side::Client, decoded, capture, state);
        }
        Err(_) => {
            state.failed = true;
        }
    }
}

fn handle_decrypted(
    side: Side,
    record: DecryptedRecord,
    capture: &Arc<Mutex<Capture>>,
    state: &mut DecryptState,
) {
    match record.content_type {
        CONTENT_APPLICATION => {
            record_plaintext(side, &record.content, capture);
        }
        CONTENT_HANDSHAKE => {
            if let Ok(messages) = state.post_handshake.feed(&record.content) {
                for message in messages {
                    if message.kind == KIND_KEY_UPDATE {
                        if let Some(keys) = state.app_keys.as_mut() {
                            let _ = keys.update();
                        }
                    }
                }
            }
        }
        _ => {}
    }
}

fn record_plaintext(side: Side, data: &[u8], capture: &Arc<Mutex<Capture>>) {
    if data.is_empty() {
        return;
    }
    let mut capture = capture.lock().unwrap_or_else(|error| error.into_inner());
    let host = capture.host.clone();
    match side {
        Side::Client => {
            capture.client_bytes += data.len() as u64;
            capture.client_records += 1;
            if capture.client.len() < MAX_CAPTURE {
                let take = (MAX_CAPTURE - capture.client.len()).min(data.len());
                capture.client.extend_from_slice(&data[..take]);
            }
            if !capture.client_preview {
                capture.client_preview = true;
                println!(
                    "[splice] {host} CLIENT plaintext {}B: {}",
                    data.len(),
                    preview(data)
                );
            }
            if !capture.client_preface
                && capture
                    .client
                    .windows(HTTP2_PREFACE.len())
                    .any(|window| window == HTTP2_PREFACE)
            {
                capture.client_preface = true;
                println!("[splice] {host} HTTP/2 preface decrypted OK");
            }
        }
        Side::Server => {
            capture.server_bytes += data.len() as u64;
            capture.server_records += 1;
            if capture.server.len() < MAX_CAPTURE {
                let take = (MAX_CAPTURE - capture.server.len()).min(data.len());
                capture.server.extend_from_slice(&data[..take]);
            }
            if !capture.server_preview {
                capture.server_preview = true;
                println!(
                    "[splice] {host} SERVER plaintext {}B: {}",
                    data.len(),
                    preview(data)
                );
            }
        }
    }
}

fn write_capture(out_dir: &PathBuf, id: usize, capture: &Arc<Mutex<Capture>>) {
    let capture = capture.lock().unwrap_or_else(|error| error.into_inner());
    let safe_host: String = capture
        .host
        .chars()
        .map(|character| {
            if character.is_ascii_alphanumeric() || character == '.' || character == '-' {
                character
            } else {
                '_'
            }
        })
        .collect();
    let _ = std::fs::create_dir_all(out_dir);
    if !capture.client.is_empty() {
        let path = out_dir.join(format!("conn{id}_{safe_host}_client.bin"));
        let _ = std::fs::write(path, &capture.client);
    }
    if !capture.server.is_empty() {
        let path = out_dir.join(format!("conn{id}_{safe_host}_server.bin"));
        let _ = std::fs::write(path, &capture.server);
    }
    println!(
        "[splice] done id={id} host={} client_plain={}B/{}rec server_plain={}B/{}rec",
        capture.host,
        capture.client_bytes,
        capture.client_records,
        capture.server_bytes,
        capture.server_records
    );
}

fn blind_tunnel(client: TcpStream, upstream: TcpStream) {
    let Ok(mut client_write) = client.try_clone() else {
        return;
    };
    let Ok(mut upstream_read) = upstream.try_clone() else {
        return;
    };
    thread::spawn(move || {
        let mut from = client;
        let mut to = upstream;
        let _ = io::copy(&mut from, &mut to);
        let _ = to.shutdown(Shutdown::Write);
        let _ = from.shutdown(Shutdown::Read);
    });
    thread::spawn(move || {
        let mut from = upstream_read;
        let mut to = client_write;
        let _ = io::copy(&mut from, &mut to);
        let _ = to.shutdown(Shutdown::Write);
        let _ = from.shutdown(Shutdown::Read);
    });
}

fn hex(bytes: &[u8]) -> String {
    return bytes.iter().map(|byte| format!("{byte:02x}")).collect();
}

fn preview(data: &[u8]) -> String {
    let limit = data.len().min(160);
    let mut text = String::with_capacity(limit);
    for &byte in &data[..limit] {
        if (32..=126).contains(&byte) {
            text.push(byte as char);
        } else {
            text.push('.');
        }
    }
    return text;
}
