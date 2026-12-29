#!/data/data/com.termux/files/usr/bin/bash
# Build the Fleasion Android splice_probe and copy it to /data/local/tmp.
set -e
python3 "$HOME/fleasion-android/phase1/patch_android.py" "$HOME/Fleasion"
python3 "$HOME/fleasion-android/phase2/upgrade_transparent.py" "$HOME/Fleasion/libfleasion/src/bin/splice_probe.rs"
python3 "$HOME/fleasion-android/phase3/upgrade_phase3.py" "$HOME/Fleasion/libfleasion/src/bin/splice_probe.rs"
cd "$HOME/Fleasion/libfleasion"
cargo build --release --bin splice_probe
su -c 'cp /data/data/com.termux/files/home/Fleasion/libfleasion/target/release/splice_probe /data/local/tmp/splice_probe; chmod 755 /data/local/tmp/splice_probe'
echo "build + copy done: /data/local/tmp/splice_probe"
