#!/usr/bin/env python3
"""Upgrade phase2/splice_probe.rs (transparent version) with Phase 3a request rewriting."""

from __future__ import annotations

import base64
import gzip
import sys
from pathlib import Path


def load_block() -> str:
    payload = Path(__file__).with_name("phase3_block.rs.gz.b64").read_text(encoding="ascii")
    return gzip.decompress(base64.b64decode(payload)).decode("utf-8")


BLOCK = load_block()


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise SystemExit(f"missing pattern: {label}")
    return text.replace(old, new, 1)


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("splice_probe.rs")
    text = target.read_text(encoding="utf-8")
    if "fn relay_client_active" in text and '"--auto-swap"' in text:
        print("already upgraded:", target)
        return
    if "fn handle_transparent" not in text:
        raise SystemExit("target is not the transparent version; run upgrade_transparent.py first")

    text = replace_once(
        text,
        "use std::path::PathBuf;",
        "use std::path::{Path, PathBuf};",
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
use serde_json::Value;""",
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
    replacements: Vec<(u64, u64)>,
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
    let mut replacements: Vec<(u64, u64)> = Vec::new();
    let mut auto_swap = false;
    let mut rules_file: Option<PathBuf> = None;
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
                            replacements.push((old, new));
                        }
                    }
                }
            }
            "--auto-swap" => {
                auto_swap = true;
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
        """    if rules_file.is_none() && Path::new("/data/local/tmp/fl_rules.txt").exists() {
        rules_file = Some(PathBuf::from("/data/local/tmp/fl_rules.txt"));
    }
    if let Some(path) = &rules_file {
        let file_rules = load_rules_file(path);
        println!(
            "[rules] loaded {} rule(s) from {}",
            file_rules.len(),
            path.display()
        );
        replacements.extend(file_rules);
    }
    println!(
        "[rules] {} rule(s), auto_swap={}",
        replacements.len(),
        auto_swap
    );
    Config {
        port,
        hosts,
        out_dir,
        transparent,
        replacements,
        auto_swap,
    }
}""",
        "Config construction",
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
    let client_rules = config.replacements.clone();
    let client_auto_swap = config.auto_swap;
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
    rules: Vec<(u64, u64)>,
    auto_swap: bool,
    keys: SharedKeys,
    capture: Arc<Mutex<Capture>>,
) {
    if (!rules.is_empty() || auto_swap) && host == "assetdelivery.roblox.com" {
        relay_client_active(client, upstream, cipher, host, rules, auto_swap, keys, capture);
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
