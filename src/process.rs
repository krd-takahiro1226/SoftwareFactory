use anyhow::Result;
use serde::{Deserialize, Serialize};
use std::{
    fs::{self, File},
    os::unix::process::CommandExt,
    path::Path,
    process::{Command, Stdio},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

pub static INTERRUPTED: AtomicBool = AtomicBool::new(false);

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct Output {
    pub command: Vec<String>,
    pub code: Option<i32>,
    pub stdout: String,
    pub stderr: String,
    pub reason: Option<String>,
}

pub struct Control<'a> {
    pub dir: &'a Path,
    pub deadline: Instant,
    pub limit: Duration,
}

impl Control<'_> {
    pub fn stop(&self) -> Option<&'static str> {
        if INTERRUPTED.load(Ordering::Relaxed) || self.dir.join("cancel").exists() {
            Some("cancelled")
        } else if Instant::now() >= self.deadline {
            Some("timeout")
        } else {
            None
        }
    }

    pub fn run(&self, cwd: &Path, argv: &[String], input: &str, log: &Path) -> Result<Output> {
        fs::create_dir_all(log)?;
        let stdin = log.join("stdin");
        let stdout = log.join("stdout");
        let stderr = log.join("stderr");
        fs::write(&stdin, input)?;
        let mut result = Output {
            command: argv.to_vec(),
            ..Default::default()
        };
        let start = Instant::now();
        if let Some(reason) = self.stop() {
            result.reason = Some(reason.into());
            return Ok(result);
        }
        let child = Command::new(&argv[0])
            .args(&argv[1..])
            .current_dir(cwd)
            .env("CARGO_BUILD_JOBS", "2")
            .stdin(File::open(stdin)?)
            .stdout(Stdio::from(File::create(&stdout)?))
            .stderr(Stdio::from(File::create(&stderr)?))
            .process_group(0)
            .spawn();
        match child {
            Err(e) => result.reason = Some(format!("spawn: {e}")),
            Ok(mut child) => loop {
                if let Some(reason) = self
                    .stop()
                    .or_else(|| (start.elapsed() >= self.limit).then_some("timeout"))
                {
                    result.reason = Some(reason.into());
                    // The child has its own Unix process group, including normal descendants.
                    unsafe {
                        libc::kill(-(child.id() as i32), libc::SIGKILL);
                    }
                    result.code = child.wait()?.code();
                    break;
                }
                if let Some(status) = child.try_wait()? {
                    result.code = status.code();
                    if !status.success() {
                        result.reason = Some(status.to_string());
                    }
                    break;
                }
                std::thread::sleep(Duration::from_millis(40));
            },
        }
        let read =
            |path| -> Result<String> { Ok(String::from_utf8_lossy(&fs::read(path)?).into_owned()) };
        result.stdout = read(stdout)?;
        result.stderr = read(stderr)?;
        Ok(result)
    }
}
