use crate::{Control, Output, Task};
use anyhow::Result;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{fs, path::Path};

#[derive(Debug, Default, Serialize, Deserialize)]
pub struct Run {
    pub output: Output,
    pub session: Option<String>,
    pub usage: Vec<Value>,
    #[serde(default)]
    pub elapsed_ms: Option<u64>,
    pub events: Vec<Value>,
}

pub struct Request<'a> {
    pub task: &'a Task,
    pub work: &'a Path,
    pub log: &'a Path,
    pub prompt: String,
    pub control: &'a Control<'a>,
}

pub trait Runner {
    fn run(&self, request: Request<'_>) -> Result<Run>;
}

pub struct Codex;

impl Runner for Codex {
    fn run(&self, r: Request<'_>) -> Result<Run> {
        let mut args = vec![
            "codex",
            "exec",
            "--json",
            "--sandbox",
            "workspace-write",
            "--skip-git-repo-check",
            "--ephemeral",
            "--no-subagents",
        ]
        .into_iter()
        .map(String::from)
        .collect::<Vec<_>>();
        let retry = r
            .log
            .parent()
            .and_then(Path::file_name)
            .is_some_and(|n| n != "1");
        let model = if retry && r.task.retry_model.is_some() {
            &r.task.retry_model
        } else {
            &r.task.model
        };
        for (flag, value) in [("--model", model), ("--effort", &r.task.effort)] {
            if let Some(value) = value {
                args.extend([flag.into(), value.clone()]);
            }
        }
        args.push("-".into());
        Ok(parse(r.control.run(r.work, &args, &r.prompt, r.log)?))
    }
}

fn parse(output: Output) -> Run {
    let mut run = Run {
        output,
        ..Default::default()
    };
    let mut done = false;
    for line in run.output.stdout.lines() {
        let Ok(event) = serde_json::from_str::<Value>(line) else {
            run.output.reason.get_or_insert("invalid JSONL".into());
            continue;
        };
        match event["type"].as_str() {
            Some("thread.started") => run.session = event["thread_id"].as_str().map(String::from),
            Some("turn.completed") => {
                done = true;
                if !event["usage"].is_null() {
                    run.usage.push(event["usage"].clone());
                }
            }
            Some("turn.failed" | "error") | None => {
                run.output.reason.get_or_insert("agent event error".into());
            }
            _ => {}
        }
        run.events.push(event);
    }
    if !done || run.session.is_none() {
        run.output.reason.get_or_insert("incomplete JSONL".into());
    }
    run
}

pub struct Fake;

impl Runner for Fake {
    fn run(&self, r: Request<'_>) -> Result<Run> {
        let prompt: Value = serde_json::from_str(&r.prompt)?;
        let repair = prompt["failures"].as_array().is_some_and(|items| {
            items
                .iter()
                .any(|item| item["name"] == "unit" || item["name"] == "bdd")
        });
        let op = if repair { "+" } else { "-" };
        fs::create_dir_all(r.log)?;
        fs::write(r.log.join("stdin"), r.prompt)?;
        fs::write(
            r.work.join("src/lib.rs"),
            format!("pub fn add(a: i32, b: i32) -> i32 {{\n    a {op} b\n}}\n"),
        )?;
        Ok(Run {
            output: Output {
                command: vec!["fake".into()],
                code: Some(0),
                stdout: "success".into(),
                ..Default::default()
            },
            events: vec![json!({"type":"fake","repair":repair})],
            ..Default::default()
        })
    }
}

#[test]
fn event_contract() {
    let parse_lines = |s: &str| {
        parse(Output {
            stdout: s.into(),
            ..Default::default()
        })
    };
    let run = parse_lines(
        r#"{"type":"thread.started","thread_id":"abc"}
{"type":"turn.completed","usage":{"input_tokens":10}}"#,
    );
    assert_eq!(run.session.as_deref(), Some("abc"));
    assert_eq!(run.usage[0]["input_tokens"], 10);
    assert!(run.output.reason.is_none());
    for bad in ["success", "{}", r#"{"type":"turn.failed"}"#] {
        assert!(parse_lines(bad).output.reason.is_some());
    }
}
