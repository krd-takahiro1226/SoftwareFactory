use sha2::{Digest, Sha256};
use std::{fs, path::PathBuf, process::Command};

fn main() {
    let mut files: Vec<PathBuf> = ["src", "workflow"]
        .iter()
        .flat_map(|dir| fs::read_dir(dir).unwrap())
        .map(|entry| entry.unwrap().path())
        .filter(|path| path.is_file())
        .collect();
    files.extend(["Cargo.toml", "Cargo.lock", "build.rs"].map(PathBuf::from));
    files.sort();
    let mut hash = Sha256::new();
    for path in files {
        println!("cargo:rerun-if-changed={}", path.display());
        hash.update(path.to_string_lossy().as_bytes());
        hash.update(fs::read(path).unwrap());
    }
    let git = Command::new("git")
        .args(["rev-parse", "HEAD"])
        .output()
        .ok()
        .filter(|out| out.status.success())
        .map(|out| String::from_utf8_lossy(&out.stdout).trim().to_string())
        .unwrap_or_else(|| "unknown".into());
    println!("cargo:rerun-if-changed=.git/HEAD");
    println!("cargo:rerun-if-changed=.git/packed-refs");
    if let Ok(out) = Command::new("git")
        .args(["symbolic-ref", "-q", "HEAD"])
        .output()
        && out.status.success()
    {
        println!(
            "cargo:rerun-if-changed=.git/{}",
            String::from_utf8_lossy(&out.stdout).trim()
        );
    }
    println!("cargo:rustc-env=FACTORY_GIT={git}");
    println!("cargo:rustc-env=FACTORY_BUILD={:x}", hash.finalize());
}
