use anyhow::{Result, bail, ensure};
use factory::{State, agent, directory, execute, process::INTERRUPTED, read};
use std::{env, fs, path::Path, sync::atomic::Ordering};

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let root = Path::new(".factory");
    match args.as_slice() {
        [op, id] if op == "status" => {
            println!(
                "{}",
                serde_json::to_string_pretty(&read(&directory(root, id)?)?)?
            );
        }
        [op, id] if op == "cancel" => {
            let dir = directory(root, id)?;
            read(&dir)?;
            fs::write(dir.join("cancel"), "")?;
        }
        [op, id, path] if op == "inspect" => {
            let task = serde_json::from_slice(&fs::read(path)?)?;
            println!(
                "{}",
                serde_json::to_string(&factory::inspect(root, id, &task)?)?
            );
        }
        [op, id, path, mode] if op == "run" => {
            let runner: &dyn agent::Runner = match mode.as_str() {
                "fake" => &agent::Fake,
                "codex" => &agent::Codex,
                _ => bail!("expected fake or codex"),
            };
            ctrlc::set_handler(|| INTERRUPTED.store(true, Ordering::Relaxed))?;
            let task = serde_json::from_slice(&fs::read(path)?)?;
            let report = execute(root, id, &task, runner)?;
            println!(
                "{:?} attempts={} {} / {}",
                report.state,
                report.attempts.len(),
                report.reason,
                directory(root, id)?.join("report.json").display()
            );
            ensure!(report.state == State::Completed, "task did not complete");
        }
        _ => bail!(
            "factory run ID TASK.json fake|codex | inspect ID TASK.json | status ID | cancel ID"
        ),
    }
    Ok(())
}
