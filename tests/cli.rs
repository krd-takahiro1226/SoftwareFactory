use factory::{State, Task, read};
use std::{fs, process::Command, time::Duration};

#[test]
fn interruption_lock_and_cancellation() {
    let tmp = tempfile::tempdir().unwrap();
    let root = tmp.path();
    let dir = root.join(".factory/demo");
    let mut task: Task = serde_json::from_str(include_str!("../tasks/add.json")).unwrap();
    task.source = task.source.canonicalize().unwrap();
    task.approved = task.approved.canonicalize().unwrap();
    task.gates.truncate(1);
    task.gates[0].command = vec!["sleep".into(), "2".into()];
    fs::write(root.join("task.json"), serde_json::to_vec(&task).unwrap()).unwrap();
    let cli = |op: &str| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_factory"));
        cmd.current_dir(root).args([op, "demo"]);
        if op == "run" {
            cmd.args(["task.json", "fake"]);
        }
        cmd
    };
    let wait = |n| {
        for _ in 0..200 {
            if read(&dir).is_ok_and(|r| r.state == State::Verifying && r.attempts.len() == n) {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        panic!("verification did not start");
    };
    let mut child = cli("run").spawn().unwrap();
    wait(1);
    let duplicate = cli("run").output().unwrap();
    assert!(String::from_utf8_lossy(&duplicate.stderr).contains("busy"));
    child.kill().unwrap();
    child.wait().unwrap();
    let mut resumed = cli("run").spawn().unwrap();
    wait(2);
    assert!(cli("cancel").status().unwrap().success());
    assert!(!resumed.wait().unwrap().success());
    let report = read(&dir).unwrap();
    assert_eq!(report.state, State::Cancelled);
    assert_eq!(report.attempts.len(), 2);
    assert!(report.history.contains(&State::Rework));
}

#[test]
#[ignore = "requires authenticated Codex and consumes quota"]
fn codex_smoke() {
    let tmp = tempfile::tempdir().unwrap();
    let mut task: Task = serde_json::from_str(include_str!("../tasks/add.json")).unwrap();
    task.max_attempts = 1;
    let report = factory::execute(tmp.path(), "smoke", &task, &factory::agent::Codex).unwrap();
    assert_eq!(report.state, State::Completed, "{report:?}");
    assert!(report.attempts[0].agent.as_ref().unwrap().session.is_some());
}
