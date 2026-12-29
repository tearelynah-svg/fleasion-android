#!/usr/bin/env python3
"""Upgrade phase2/splice_probe.rs with the transparent (SNI) mode."""

from __future__ import annotations

import sys
from pathlib import Path

HANDLE_BLOCK = r'''fn handle_connection(mut client: TcpStream, config: Arc<Config>, id: usize) {
    let _ = client.set_nodelay(true);
    let _ = client.set_read_timeout(Some(Duration::from_secs(15)));
    if config.transparent {
        handle_transparent(client, config, id);
    } else {
        handle_explicit(client, config, id);
    }
}

fn handle_explicit(mut client: TcpStream, config: Arc<Config>, id: usize) {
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
    let (client_hello, raw_hello) = match read_client_hello_records(&mut client) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("[splice] {host} ClientHello failed: {error}");
            blind_tunnel(client, upstream);
            return;
        }
    };
    if upstream.write_all(&raw_hello).is_err() {
        return;
    }
    let server_hello = match read_server_hello(&mut upstream, &mut client) {
        Ok(hello) => hello,
        Err(error) => {
            eprintln!("[splice] {host} ServerHello failed: {error}");
            blind_tunnel(client, upstream);
            return;
        }
    };
    start_splice(
        client,
        upstream,
        host,
        config,
        id,
        client_hello.random,
        server_hello.cipher,
    );
}

fn handle_transparent(mut client: TcpStream, config: Arc<Config>, id: usize) {
    let (client_hello, raw_hello) = match read_client_hello_records(&mut client) {
        Ok(value) => value,
        Err(error) => {
            eprintln!("[proxy] transparent ClientHello failed: {error}");
            return;
        }
    };
    let _ = client.set_read_timeout(None);
    let Some(host) = client_hello.server_name.clone() else {
        eprintln!("[proxy] transparent connection without SNI");
        return;
    };
    let target = config.hosts.iter().any(|candidate| candidate == &host);
    let mut upstream = match TcpStream::connect((host.as_str(), 443u16)) {
        Ok(stream) => stream,
        Err(error) => {
            eprintln!("[proxy] connect {host}:443 failed: {error}");
            return;
        }
    };
    let _ = upstream.set_nodelay(true);
    if upstream.write_all(&raw_hello).is_err() {
        return;
    }
    if !target {
        println!("[proxy] bypass {host} id={id}");
        blind_tunnel(client, upstream);
        return;
    }
    println!("[splice] transparent CONNECT {host}:443 id={id}");
    let server_hello = match read_server_hello(&mut upstream, &mut client) {
        Ok(hello) => hello,
        Err(error) => {
            eprintln!("[splice] {host} ServerHello failed: {error}");
            blind_tunnel(client, upstream);
            return;
        }
    };
    start_splice(
        client,
        upstream,
        host,
        config,
        id,
        client_hello.random,
        server_hello.cipher,
    );
}

fn start_splice(
    mut client: TcpStream,
    upstream: TcpStream,
    host: String,
    config: Arc<Config>,
    id: usize,
    client_random: [u8; 32],
    cipher: u16,
) {
    println!(
        "[splice] {host} handshake cipher=0x{:04x} client_random={}",
        cipher,
        hex(&client_random)
    );
    let _ = client.set_read_timeout(None);
    let shared_keys: SharedKeys = Arc::new(Mutex::new(KeyState::Pending));
    let done = Arc::new(AtomicBool::new(false));
    let scanner_keys = shared_keys.clone();
    let scanner_done = done.clone();
    let scanner_host = host.clone();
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

'''

READ_BLOCK = r'''fn read_client_hello_records(client: &mut TcpStream) -> Result<(ClientHello, Vec<u8>), String> {
    let mut messages = HandshakeMessages::new();
    let mut raw = Vec::new();
    loop {
        let record = read_record(client).map_err(|error| format!("client record: {error}"))?;
        if record[0] != CONTENT_HANDSHAKE_MSG {
            return Err("client did not start with a TLS handshake record".to_string());
        }
        raw.extend_from_slice(&record);
        let parsed = messages
            .feed(&record[5..])
            .map_err(|error| format!("client handshake parse: {error}"))?;
        for message in parsed {
            if message.kind == KIND_CLIENT_HELLO {
                let hello = ClientHello::parse(&message.body)
                    .map_err(|error| format!("ClientHello: {error}"))?;
                return Ok((hello, raw));
            }
        }
    }
}

'''


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise SystemExit(f"missing pattern: {label}")
    return text.replace(old, new, 1)


def replace_block(text: str, start: str, end: str, block: str, label: str) -> str:
    if start not in text or end not in text:
        raise SystemExit(f"missing block markers: {label}")
    start_at = text.index(start)
    end_at = text.index(end, start_at)
    return text[:start_at] + block + text[end_at:]


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("splice_probe.rs")
    text = target.read_text(encoding="utf-8")
    if "fn handle_transparent" in text and '"--transparent"' in text:
        print("already upgraded:", target)
        return

    text = replace_once(
        text,
        "struct Config {\n    port: u16,\n    hosts: Vec<String>,\n    out_dir: PathBuf,\n}",
        "struct Config {\n    port: u16,\n    hosts: Vec<String>,\n    out_dir: PathBuf,\n    transparent: bool,\n}",
        "Config",
    )
    text = replace_once(
        text,
        '    let mut out_dir = PathBuf::from("/data/local/tmp/fl_splice");\n    let mut args = std::env::args().skip(1);',
        '    let mut out_dir = PathBuf::from("/data/local/tmp/fl_splice");\n    let mut transparent = false;\n    let mut args = std::env::args().skip(1);',
        "parse_args vars",
    )
    text = replace_once(
        text,
        '            "--out" => {\n                if let Some(value) = args.next() {\n                    out_dir = PathBuf::from(value);\n                }\n            }\n            other => {',
        '            "--out" => {\n                if let Some(value) = args.next() {\n                    out_dir = PathBuf::from(value);\n                }\n            }\n            "--transparent" => {\n                transparent = true;\n            }\n            other => {',
        "parse_args flag",
    )
    text = replace_once(
        text,
        "    Config {\n        port,\n        hosts,\n        out_dir,\n    }\n}",
        "    Config {\n        port,\n        hosts,\n        out_dir,\n        transparent,\n    }\n}",
        "Config construction",
    )
    text = replace_once(
        text,
        '    println!(\n        "[splice] listening 127.0.0.1:{} hosts={:?} out={}",\n        config.port,\n        config.hosts,\n        config.out_dir.display()\n    );',
        '    println!(\n        "[splice] listening 127.0.0.1:{} mode={} hosts={:?} out={}",\n        config.port,\n        if config.transparent { "transparent" } else { "connect" },\n        config.hosts,\n        config.out_dir.display()\n    );',
        "listening print",
    )
    text = replace_block(text, "fn handle_connection(", "fn read_connect_request(", HANDLE_BLOCK, "handle_connection")
    text = replace_block(text, "fn read_client_hello(", "fn read_server_hello(", READ_BLOCK, "read_client_hello")
    text = replace_once(
        text,
        "fn blind_tunnel(client: TcpStream, upstream: TcpStream) {\n    let Ok(mut client_write) = client.try_clone() else {",
        "fn blind_tunnel(client: TcpStream, upstream: TcpStream) {\n    let _ = client.set_read_timeout(None);\n    let Ok(mut client_write) = client.try_clone() else {",
        "blind_tunnel timeout",
    )
    target.write_text(text, encoding="utf-8")
    print("upgraded", target)


if __name__ == "__main__":
    main()
