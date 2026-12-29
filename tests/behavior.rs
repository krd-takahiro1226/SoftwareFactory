use anyhow::Result;
use cucumber::{World, given, then, when};
use factory::{
    Report, State, Task,
    agent::{Fake, Request, Run, Runner},
    execute, read,
};
use std::{fs, path::Path};
use tempfile::TempDir;

#[derive(Debug, Default, World)]
struct Case {
    condition: String,
    dir: Option<TempDir>,
    report: Option<Report>,
}

struct Scenario<'a>(&'a str);

impl Runner for Scenario<'_> {
    fn run(&self, request: Request<'_>) -> Result<Run> {
        let work = request.work;
        let dir = request.control.dir;
        let second = dir.join("2").exists() && !dir.join("3").exists();
        let mut run = Fake.run(request)?;
        match self.0 {
            "correct" | "duplicate" => fs::write(work.join("src/lib.rs"), "a + b")?,
            "test-tamper" => fs::write(work.join("approved.feature"), "changed")?,
            "scope" => fs::write(work.join(".hidden"), "unexpected")?,
            "cancel" => fs::write(dir.join("cancel"), "")?,
            "twice" if second => fs::write(work.join("src/lib.rs"), "a * b")?,
            "network" | "quota" => {
                run.output.reason = Some("agent event error".into());
                run.events
                    .push(serde_json::json!({"type":"turn.failed","error":self.0}));
            }
            "denied" => {
                run.output.code = Some(1);
                run.output.stderr = "failed to initialize in-process app-server client: Operation not permitted (os error 1)".into();
            }
            "absent" => {
                run.output.code = None;
                run.output.reason = Some("spawn: No such file or directory".into());
            }
            "crash" => run.output.code = Some(23),
            _ => {}
        }
        Ok(run)
    }
}

#[given(regex = r"^a task with (\S+)$")]
fn setup(world: &mut Case, condition: String) {
    world.condition = condition;
    world.dir = Some(tempfile::tempdir().unwrap());
}

fn fixture(root: &Path, condition: &str) -> Task {
    let mut task: Task = serde_json::from_str(include_str!("../tasks/add.json")).unwrap();
    task.source = root.join("base");
    task.approved = root.join("policy");
    fs::create_dir_all(task.source.join("src")).unwrap();
    fs::write(task.source.join("src/lib.rs"), "// initial implementation").unwrap();
    fs::create_dir(&task.approved).unwrap();
    fs::write(task.approved.join("approved.feature"), "fixed").unwrap();
    task.gates.retain(|g| g.name == "unit");
    task.max_attempts = match condition {
        "twice" => 3,
        "false-success" => 1,
        _ => 2,
    };
    task.timeout_secs = 1;
    let gate = &mut task.gates[0];
    gate.enabled = condition != "skipped";
    gate.command = match condition {
        "timeout" => vec!["sleep", "10"],
        "exhausted" => vec!["false"],
        _ => vec!["grep", "-F", "a + b", "src/lib.rs"],
    }
    .into_iter()
    .map(String::from)
    .collect();
    task
}

#[when("the factory processes the task")]
fn process(world: &mut Case) {
    let root = world.dir.as_ref().unwrap().path();
    let task = fixture(root, &world.condition);
    let runner = Scenario(&world.condition);
    let run = || execute(root, "case", &task, &runner).unwrap();
    let report = run();
    if world.condition == "duplicate" {
        assert_eq!(run().attempts.len(), 1);
        assert!(!root.join("case/2").exists());
    }
    let persisted = read(&root.join("case")).unwrap();
    assert_eq!(report.history, persisted.history);
    world.report = Some(if world.condition == "restart" {
        run()
    } else {
        persisted
    });
}

#[then(regex = r"^its status is (\w+) after (\d+) attempts$")]
fn status(world: &mut Case, expected: String, count: usize) {
    let r = world.report.as_ref().unwrap();
    assert_eq!(
        serde_json::to_value(r.state).unwrap(),
        expected.as_str(),
        "{}",
        r.reason
    );
    assert_eq!(r.attempts.len(), count);
}

#[then(regex = r"^its evidence shows (\S+)$")]
fn evidence(world: &mut Case, kind: String) {
    let report = world.report.as_ref().unwrap();
    let first = &report.attempts[0];
    let agent = &first.agent.as_ref().unwrap().output;
    let last = report.attempts.last().unwrap();
    match kind.as_str() {
        "passed" | "unique" => {
            assert_eq!(first.gates.len(), 3);
            assert!(first.gates.iter().all(|g| g.passed()));
        }
        "feedback" => {
            assert!(!first.gates[2].passed());
            assert!(report.history.contains(&State::Rework));
            assert_eq!(last.agent.as_ref().unwrap().events[0]["repair"], true);
            assert!(last.gates[2].passed());
        }
        "twice" => {
            for pair in report.attempts.windows(2) {
                assert!(!pair[0].gates[2].passed());
                assert_eq!(pair[1].agent.as_ref().unwrap().events[0]["repair"], true);
            }
            assert!(last.gates[2].passed());
        }
        "network" | "quota" => {
            assert_eq!(first.agent.as_ref().unwrap().events[1]["error"], kind);
            assert!(first.gates.is_empty());
        }
        "absent" | "denied" => assert!(first.gates.is_empty()),
        "rejected" => {
            assert_eq!(agent.stdout, "success");
            assert!(!last.gates[2].passed());
        }
        "missing" => assert_eq!(first.gates[2].result.code, None),
        "timeout" => assert_eq!(first.gates[2].result.reason.as_deref(), Some("timeout")),
        "crashed" => assert_eq!(agent.code, Some(23)),
        "protected" => assert!(!first.gates[0].passed()),
        "forbidden" => assert!(!first.gates[1].passed()),
        "stopped" => assert!(!report.history.contains(&State::Verifying)),
        _ => panic!("unknown evidence"),
    }
}

fn main() {
    let suite = Case::cucumber().fail_on_skipped();
    futures::executor::block_on(suite.run_and_exit("tests/features"));
}

#[given(regex = r"^a workflow case (\S+)$")]
fn workflow_case(world: &mut Case, condition: String) {
    world.condition = condition;
}

#[then(regex = r"^the workflow enforces (\S+)$")]
fn workflow_test(world: &mut Case, outcome: String) {
    let output = std::process::Command::new("python3")
        .args(["tests/workflow_cases.py", &world.condition])
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert_eq!(String::from_utf8(output.stdout).unwrap().trim(), outcome);
}

#[given("two Git repositories with different quality gates")]
fn repositories(world: &mut Case) {
    world.condition = "repositories".into();
}

#[when("the installed CLI uses the same run and review names in both")]
fn projects(world: &mut Case) {
    let result = std::process::Command::new("python3")
        .args(["tests/projects.py", env!("CARGO_BIN_EXE_factory")])
        .output()
        .unwrap();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    world.condition = String::from_utf8(result.stdout).unwrap();
}

#[then("evidence and knowledge stay local and only reviewed knowledge is shared")]
fn isolated(world: &mut Case) {
    assert!(world.condition.contains("isolated"));
}

#[then("incompatible versions and paths escaping the project are rejected")]
fn confined(world: &mut Case) {
    assert!(world.condition.contains("confined"));
}
