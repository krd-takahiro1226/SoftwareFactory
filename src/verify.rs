use crate::{Control, Output, Task, workspace::*};
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use std::path::Path;

#[derive(Debug, Serialize, Deserialize)]
pub struct Evidence {
    pub name: String,
    pub hash: String,
    pub result: Output,
}

impl Evidence {
    pub fn passed(&self) -> bool {
        self.result.code == Some(0) && self.result.reason.is_none()
    }
}

pub fn verify(
    task: &Task,
    base: &Tree,
    approved: &Tree,
    work: &Path,
    log: &Path,
    control: &Control<'_>,
) -> Result<Vec<Evidence>> {
    let candidate = snapshot(work)?;
    let digest = hash(&candidate);
    let mut records = Vec::new();
    for name in ["protected", "scope"] {
        let mut bad = std::collections::BTreeSet::new();
        for path in base.keys().chain(candidate.keys()) {
            if base.get(path) == candidate.get(path) {
                continue;
            }
            let protected = approved.contains_key(path);
            if (name == "protected" && protected)
                || (name == "scope" && !task.allowed.contains(path))
            {
                bad.insert(path);
            }
        }
        records.push(Evidence {
            name: name.into(),
            hash: digest.clone(),
            result: Output {
                command: vec!["internal".into(), name.into()],
                code: Some(i32::from(!bad.is_empty())),
                stdout: serde_json::to_string(&bad)?,
                reason: (!bad.is_empty()).then(|| format!("unexpected changes: {bad:?}")),
                ..Default::default()
            },
        });
    }
    let safe = records.iter().all(Evidence::passed);
    let cwd = log.join("verify");
    if safe {
        let mut tree = candidate.clone();
        tree.extend(approved.clone());
        materialize(&tree, &cwd)?;
    }
    let mut stopped = !safe;
    for (index, gate) in task.gates.iter().enumerate() {
        let result = if stopped || !gate.enabled {
            Output {
                command: gate.command.clone(),
                reason: Some("not executed".into()),
                ..Default::default()
            }
        } else {
            control.run(&cwd, &gate.command, "", &log.join(format!("gate-{index}")))?
        };
        stopped |= control.stop().is_some()
            || result.reason.as_deref() == Some("timeout")
            || (gate.enabled && result.code.is_none());
        records.push(Evidence {
            name: gate.name.clone(),
            hash: digest.clone(),
            result,
        });
    }
    if safe && control.stop().is_none() {
        ensure!(
            hash(&snapshot(work)?) == digest,
            "workspace changed during verification"
        );
        for (name, (mode, bytes)) in candidate.iter().chain(approved) {
            use std::os::unix::fs::PermissionsExt;
            let path = cwd.join(name);
            let meta = path.symlink_metadata()?;
            ensure!(
                meta.is_file()
                    && meta.permissions().mode() & 0o777 == *mode
                    && std::fs::read(path)?.as_slice() == bytes.as_slice(),
                "verification input changed: {name}"
            );
        }
    }
    Ok(records)
}

pub fn complete(task: &Task, records: &[Evidence]) -> bool {
    records.len() == task.gates.len() + 2
        && records[0].hash == records[1].hash
        && records[0].name == "protected"
        && records[0].passed()
        && records[1].name == "scope"
        && records[1].passed()
        && task.gates.iter().zip(&records[2..]).all(|(gate, record)| {
            record.name == gate.name
                && record.hash == records[0].hash
                && (!gate.required || record.passed())
        })
}

pub fn validate(task: &Task, base: &Tree, approved: &Tree) -> Result<()> {
    ensure!(
        task.max_attempts > 0 && task.timeout_secs > 0 && task.total_secs > 0,
        "invalid limits"
    );
    ensure!(task.gates.iter().any(|g| g.required), "no required gate");
    let mut names = std::collections::HashSet::from(["scope", "protected"]);
    for gate in &task.gates {
        ensure!(
            !gate.name.is_empty() && names.insert(&gate.name) && !gate.command.is_empty(),
            "invalid gate"
        );
    }
    ensure!(
        approved
            .keys()
            .all(|k| !base.contains_key(k) && !task.allowed.contains(k)),
        "approved overlap"
    );
    Ok(())
}

#[test]
fn missing_or_mixed_evidence_never_passes() {
    let task: Task = serde_json::from_str(include_str!("../tasks/add.json")).unwrap();
    let mut records: Vec<_> = ["protected", "scope"]
        .into_iter()
        .chain(task.gates.iter().map(|g| g.name.as_str()))
        .map(|name| Evidence {
            name: name.into(),
            hash: "candidate".into(),
            result: Output {
                code: Some(0),
                ..Default::default()
            },
        })
        .collect();
    assert!(complete(&task, &records));
    assert!(!complete(&task, &[]));
    assert!(!complete(&task, &records[..records.len() - 1]));
    records[2].hash = "stale".into();
    assert!(!complete(&task, &records));
}
