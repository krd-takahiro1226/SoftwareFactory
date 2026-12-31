mod syntax;
use anyhow::{Result, bail, ensure};
use factory::{State, agent, directory, execute, process::INTERRUPTED, read};
use std::{env, fs, path::Path, sync::atomic::Ordering};

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    if args.first().is_some_and(|a| a == "--project") {
        return project(&args[1..]);
    }
    let root = Path::new(".factory");
    match args.as_slice() {
        [op] if op == "rust-structure" => syntax::extract()?,
        [op] if op == "--version" => println!(
            "factory {} build={} git={}",
            env!("CARGO_PKG_VERSION"),
            env!("FACTORY_BUILD"),
            env!("FACTORY_GIT")
        ),
        [op] if op == "--help" => println!(
            "factory --project GIT_ROOT new|init|diagnose|migrate|rollback|develop|context|search|promote
Developer tools: run|inspect|status|cancel|draft|serve|resume
See factory --project --help"
        ),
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
            eprintln!("Step 1 engine only. This result does not certify normal delivery.");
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

// Package the review console with cargo install. Import only the bundled modules.
fn project(args: &[String]) -> Result<()> {
    let bundle = tempfile::tempdir()?;
    for (name, content) in [
        (
            "compatibility.py",
            include_str!("../workflow/compatibility.py"),
        ),
        ("budget.py", include_str!("../workflow/budget.py")),
        ("governance.py", include_str!("../workflow/governance.py")),
        ("context.py", include_str!("../workflow/context.py")),
        ("commands.py", include_str!("../workflow/commands.py")),
        ("learning.py", include_str!("../workflow/learning.py")),
        ("retrieval.py", include_str!("../workflow/retrieval.py")),
        ("evaluation.py", include_str!("../workflow/evaluation.py")),
        ("project.py", include_str!("../workflow/project.py")),
        ("develop.py", include_str!("../workflow/develop.py")),
        ("factory.py", include_str!("../workflow/factory.py")),
        ("engine.py", include_str!("../workflow/engine.py")),
        ("spec.py", include_str!("../workflow/spec.py")),
        ("app.js", include_str!("../workflow/app.js")),
        ("index.html", include_str!("../workflow/index.html")),
    ] {
        fs::write(bundle.path().join(name), content)?;
    }
    let status = std::process::Command::new("python3")
        .args([
            "-I",
            "-B",
            "-c",
            "import sys; sys.path.insert(0, sys.argv.pop(1)); import project; project.main()",
        ])
        .arg(bundle.path())
        .arg(env::current_exe()?)
        .arg(env!("CARGO_PKG_VERSION"))
        .args(args)
        .status()?;
    ensure!(status.success(), "project command failed");
    Ok(())
}
