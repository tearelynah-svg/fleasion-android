//! Phase 1 probe: scan the Android Roblox process for TLS session secrets.
//!
//! Built on Fleasion's libfleasion keyscan (GPL-3.0). Run as root while the
//! Roblox app (com.roblox.client) is open.

use std::num::NonZeroUsize;
use std::time::Instant;

use libfleasion::keyscan::{procfs, AndroidScanner, Lookup, ProcMemory, StopToken, Target};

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

fn main() {
    let pid = std::env::args()
        .nth(1)
        .and_then(|value| value.parse::<u32>().ok())
        .or_else(find_roblox_pid);
    let Some(pid) = pid else {
        eprintln!(
            "No Roblox process found (com.roblox.client with libroblox mapped). Open Roblox first."
        );
        std::process::exit(2);
    };

    let maps = procfs::ProcDir::for_pid(pid).maps();
    let regions = procfs::android_regions(&maps);
    let module = procfs::android_module(&maps);
    let total_bytes: u64 = regions.iter().map(|region| region.size).sum();
    println!(
        "pid={pid} maps={} regions={} bytes={}MiB module={module:?}",
        maps.len(),
        regions.len(),
        total_bytes / (1024 * 1024)
    );

    let memory = match ProcMemory::open(pid, true) {
        Ok(memory) => memory,
        Err(error) => {
            eprintln!("Cannot open /proc/{pid}/mem: {error}");
            eprintln!("Run this binary as root (su -c /data/local/tmp/scan_android).");
            std::process::exit(3);
        }
    };

    let stop = StopToken::new();
    let mut lookup = Lookup::new(&Target::AnyTls13, &stop);
    if let Some(threads) = NonZeroUsize::new(4) {
        lookup = lookup.with_threads(threads);
    }

    let started = Instant::now();
    let found = AndroidScanner::default().scan(&memory, &regions, module, &lookup);
    println!(
        "found {} TLS connections in {:.2}s",
        found.len(),
        started.elapsed().as_secs_f64()
    );
    for (index, (client_random, _)) in found.0.iter().take(8).enumerate() {
        let hex: String = client_random.iter().map(|byte| format!("{byte:02x}")).collect();
        println!("  conn {} client_random={hex}", index + 1);
    }
    if found.is_empty() {
        println!(
            "No TLS 1.3 secrets found. Keep Roblox on a screen that loads assets (home/marketplace) and rerun."
        );
    }
}
