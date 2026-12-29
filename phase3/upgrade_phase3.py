#!/usr/bin/env python3
"""Upgrade phase2/splice_probe.rs with Phase 3 rules: ID swaps, removals and cfg input."""

from __future__ import annotations

import base64
import gzip
import sys
from pathlib import Path


def load_block() -> str:
    payload = Path(__file__).with_name("phase3_block.rs.gz.b64").read_text(encoding="ascii")
    return gzip.decompress(base64.b64decode(payload)).decode("utf-8")


def fix_block(block: str) -> str:
    """Compile fixes applied on top of the packaged block.

    Kept here so the large base64 payload does not have to be regenerated
    whenever a small borrow-checker fix is needed.
    """
    replacements = [
        (
            """fn batch_entries_mut(value: &mut Value) -> Option<&mut Vec<Value>> {
    if let Some(items) = value.as_array_mut() {
        return Some(items);
    }
    return value.get_mut("assets").and_then(Value::as_array_mut);
}""",
            """fn batch_entries_mut(value: &mut Value) -> Option<&mut Vec<Value>> {
    match value {
        Value::Array(items) => Some(items),
        Value::Object(map) => map.get_mut("assets").and_then(Value::as_array_mut),
        _ => None,
    }
}""",
        ),
        (
            """            let ready = {
                let guard = keys.lock().unwrap_or_else(|error| error.into_inner());
                match &*guard {
                    KeyState::Pending => None,
                    KeyState::Failed => Some(None),
                    KeyState::Ready(secrets) => Some(Some(secrets.clone())),
                }
            };""",
            """            let ready: Option<Option<Tls13Secrets>> = {
                let guard = keys.lock().unwrap_or_else(|error| error.into_inner());
                match &*guard {
                    KeyState::Pending => None,
                    KeyState::Failed => Some(None),
                    KeyState::Ready(secrets) => Some(Some(secrets.clone())),
                }
            };""",
        ),
    ]
    for old, new in replacements:
        if old not in block:
            raise SystemExit(f"block fix pattern missing: {old.splitlines()[0]}")
        block = block.replace(old, new)
    return block


BLOCK = fix_block(load_block())


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise SystemExit(f"missing pattern: {label}")
    return text.replace(old, new, 1)


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("splice_probe.rs")
    text = target.read_text(encoding="utf-8")
    if "fn relay_client_active" in text and '"--cfg"' in text:
        print("already upgraded:", target)
        return
    if "fn handle_transparent" not in text:
        raise SystemExit("target is not the transparent version; run upgrade_transparent.py first")

    text = replace_once(
        text,
        "use std::path::PathBuf;",
        "use std::collections::VecDeque;\nuse std::path::{Path, PathBuf};",
        "std path",
    )
    text = replace_once(
        text,
        """use libfleasion::keyscan::{
    AndroidScanner, Lookup, ProcMemory, Secrets, StopToken, Target, procfs,
};
use libfleasion::tls::{
    ClientHello, DecryptedRecord, HandshakeMessages, RecordCipher, ServerHello, TrafficKeys,
    CONTENT_APPLICATION, CONTENT_HANDSHAKE, MAX_CIPHERTEXT,
};""",
        """use flate2::read::GzDecoder;
use flate2::write::GzEncoder;
use flate2::Compression;
use libfleasion::keyscan::{
    AndroidScanner, Lookup, ProcMemory, Secrets, StopToken, Target, procfs,
};
use libfleasion::tls::{
    ClientHello, DecryptedRecord, HandshakeMessages, RecordCipher, ServerHello, TrafficKeys,
    CONTENT_ALERT, CONTENT_APPLICATION, CONTENT_HANDSHAKE, MAX_CIPHERTEXT, MAX_PLAINTEXT,
};
use serde_json::{json, Value};""",
        "imports",
    )
    text = replace_once(
        text,
        """struct Config {
    port: u16,
    hosts: Vec<String>,
    out_dir: PathBuf,
    transparent: bool,
}""",
        """struct Config {
    port: u16,
    hosts: Vec<String>,
    out_dir: PathBuf,
    transparent: bool,
    rules: RuleSet,
    auto_swap: bool,
}""",
        "Config",
    )
    text = replace_once(
        text,
        """    let mut out_dir = PathBuf::from("/data/local/tmp/fl_splice");
    let mut transparent = false;
    let mut args = std::env::args().skip(1);""",
        """    let mut out_dir = PathBuf::from("/data/local/tmp/fl_splice");
    let mut transparent = false;
    let mut cli_replacements: Vec<(u64, u64)> = Vec::new();
    let mut cli_removals: Vec<u64> = Vec::new();
    let mut cfg_file: Option<PathBuf> = None;
    let mut rules_file: Option<PathBuf> = None;
    let mut auto_swap = false;
    let mut args = std::env::args().skip(1);""",
        "parse vars",
    )
    text = replace_once(
        text,
        """            "--transparent" => {
                transparent = true;
            }
            other => {""",
        """            "--transparent" => {
                transparent = true;
            }
            "--replace" => {
                if let Some(value) = args.next() {
                    if let Some((old, new)) = value.split_once(':') {
                        if let (Ok(old), Ok(new)) = (old.parse::<u64>(), new.parse::<u64>()) {
                            cli_replacements.push((old, new));
                        }
                    }
                }
            }
            "--remove" => {
                if let Some(value) = args.next() {
                    if let Ok(old) = value.parse::<u64>() {
                        cli_removals.push(old);
                    }
                }
            }
            "--auto-swap" => {
                auto_swap = true;
            }
            "--cfg" => {
                if let Some(value) = args.next() {
                    cfg_file = Some(PathBuf::from(value));
                }
            }
            "--rules" => {
                if let Some(value) = args.next() {
                    rules_file = Some(PathBuf::from(value));
                }
            }
            other => {""",
        "parse replace",
    )
    text = replace_once(
        text,
        """    Config {
        port,
        hosts,
        out_dir,
        transparent,
    }
}""",
        """    if cfg_file.is_none() && rules_file.is_none() {
        if Path::new("/data/local/tmp/fl_cfg.json").exists() {
            cfg_file = Some(PathBuf::from("/data/local/tmp/fl_cfg.json"));
        } else if Path::new("/data/local/tmp/fl_rules.txt").exists() {
            rules_file = Some(PathBuf::from("/data/local/tmp/fl_rules.txt"));
        }
    }
    let mut rules = RuleSet::default();
    for (old, new) in cli_replacements {
        rules.set_replace(old, new);
    }
    for old in cli_removals {
        rules.set_remove(old);
    }
    if let Some(path) = &cfg_file {
        let cfg_rules = load_cfg_file(path);
        rules.merge(cfg_rules);
    }
    if let Some(path) = &rules_file {
        let file_rules = load_rules_file(path);
        println!(
            "[rules] loaded {} rule(s) from {}",
            file_rules.len(),
            path.display()
        );
        for (old, new) in file_rules {
            rules.set_replace(old, new);
        }
    }
    println!(
        "[rules] {} replacement(s), {} removal(s), auto_swap={}",
        rules.replacements.len(),
        rules.removals.len(),
        auto_swap
    );
    Config {
        port,
        hosts,
        out_dir,
        transparent,
        rules,
        auto_swap,
    }
}""",
        "Config construction",
    )
    text = replace_once(
        text,
        """    let server_keys = shared_keys.clone();
    let server_capture = capture.clone();
    let server_thread = thread::spawn(move || {
        relay_server(upstream, client, cipher, server_keys, server_capture);
    });""",
        """    let shared_http = Arc::new(Mutex::new(ResponseQueue::default()));
    let server_uses_http = host == "assetdelivery.roblox.com" && !config.rules.removals.is_empty();
    let server_keys = shared_keys.clone();
    let server_capture = capture.clone();
    let server_shared = shared_http.clone();
    let server_host = host.clone();
    let server_thread = thread::spawn(move || {
        if server_uses_http {
            relay_server_active(
                upstream,
                client,
                cipher,
                server_host,
                server_keys,
                server_capture,
                server_shared,
            );
        } else {
            relay_server(upstream, client, cipher, server_keys, server_capture);
        }
    });""",
        "server thread",
    )
    text = replace_once(
        text,
        """    let client_keys = shared_keys.clone();
    let client_capture = capture.clone();
    let client_thread = thread::spawn(move || {
        relay_client(
            client_reader,
            upstream_writer,
            cipher,
            client_keys,
            client_capture,
        );
    });""",
        """    let client_keys = shared_keys.clone();
    let client_capture = capture.clone();
    let client_host = host.clone();
    let client_rules = config.rules.clone();
    let client_auto_swap = config.auto_swap;
    let client_shared = shared_http.clone();
    let client_thread = thread::spawn(move || {
        relay_client(
            client_reader,
            upstream_writer,
            cipher,
            client_host,
            client_rules,
            client_auto_swap,
            client_keys,
            client_capture,
            client_shared,
        );
    });""",
        "client thread",
    )
    text = replace_once(
        text,
        """fn relay_client(
    mut client: TcpStream,
    mut upstream: TcpStream,
    cipher: u16,
    keys: SharedKeys,
    capture: Arc<Mutex<Capture>>,
) {
    let mut state: Option<DecryptState> = None;""",
        """fn relay_client(
    mut client: TcpStream,
    mut upstream: TcpStream,
    cipher: u16,
    host: String,
    rules: RuleSet,
    auto_swap: bool,
    keys: SharedKeys,
    capture: Arc<Mutex<Capture>>,
    shared: Arc<Mutex<ResponseQueue>>,
) {
    if (!rules.is_empty() || auto_swap) && host == "assetdelivery.roblox.com" {
        relay_client_active(
            client,
            upstream,
            cipher,
            host,
            rules,
            auto_swap,
            keys,
            capture,
            shared,
        );
        return;
    }
    let mut state: Option<DecryptState> = None;""",
        "relay_client signature",
    )
    marker = "fn decrypt_record_client("
    if marker not in text:
        raise SystemExit("missing decrypt_record_client marker")
    text = text.replace(marker, BLOCK + marker, 1)
    target.write_text(text, encoding="utf-8")
    print("upgraded", target)


if __name__ == "__main__":
    main()
