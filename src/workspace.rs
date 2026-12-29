use anyhow::{Result, ensure};
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, os::unix::fs::PermissionsExt, path::Path};

pub type Tree = BTreeMap<String, (u32, Vec<u8>)>;

pub fn snapshot(root: &Path) -> Result<Tree> {
    fn visit(root: &Path, path: &Path, tree: &mut Tree, budget: &mut u64) -> Result<()> {
        let meta = path.symlink_metadata()?;
        if meta.is_dir() {
            for entry in fs::read_dir(path)? {
                visit(root, &entry?.path(), tree, budget)?;
            }
        } else {
            ensure!(meta.is_file(), "unsupported file: {}", path.display());
            ensure!(meta.len() <= *budget, "workspace exceeds 32 MiB");
            *budget -= meta.len();
            let key = path
                .strip_prefix(root)?
                .to_str()
                .ok_or_else(|| anyhow::anyhow!("non UTF-8 path"))?;
            tree.insert(
                key.into(),
                (meta.permissions().mode() & 0o777, fs::read(path)?),
            );
        }
        Ok(())
    }
    let mut tree = Tree::new();
    let mut budget = 32 * 1024 * 1024;
    visit(root, root, &mut tree, &mut budget)?;
    Ok(tree)
}

pub fn materialize(tree: &Tree, root: &Path) -> Result<()> {
    fs::create_dir(root)?;
    for (name, (mode, bytes)) in tree {
        let path = root.join(name);
        fs::create_dir_all(path.parent().unwrap())?;
        fs::write(&path, bytes)?;
        fs::set_permissions(path, fs::Permissions::from_mode(*mode))?;
    }
    Ok(())
}

pub fn hash(tree: &Tree) -> String {
    let mut h = Sha256::new();
    for (name, (mode, bytes)) in tree {
        h.update((name.len() as u64).to_be_bytes());
        h.update(name);
        h.update(mode.to_be_bytes());
        h.update((bytes.len() as u64).to_be_bytes());
        h.update(bytes);
    }
    format!("{:x}", h.finalize())
}

#[test]
fn snapshot_rejects_links_and_preserves_content() {
    let root = tempfile::tempdir().unwrap();
    let source = root.path().join("base");
    let work = root.path().join("work");
    fs::create_dir(&source).unwrap();
    fs::write(source.join("lib"), "initial").unwrap();
    let base = snapshot(&source).unwrap();
    materialize(&base, &work).unwrap();
    assert_eq!(hash(&base), hash(&snapshot(&work).unwrap()));
    fs::write(work.join("lib"), "changed").unwrap();
    assert_ne!(hash(&base), hash(&snapshot(&work).unwrap()));
    std::os::unix::fs::symlink(&source, work.join("link")).unwrap();
    assert!(snapshot(&work).is_err());
}
