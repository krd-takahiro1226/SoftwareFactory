//! Syntax evidence only. Do not pretend to resolve traits, macros or imports.
use serde_json::{Value, json};
use syn::{
    spanned::Spanned,
    visit::{self, Visit},
};

#[derive(Default)]
struct Extractor {
    rows: Vec<Value>,
    owner: String,
}
impl Extractor {
    fn emit(&mut self, kind: &str, name: String, at: impl Spanned) {
        self.rows
            .push(json!([kind, name, at.span().start().line, self.owner]));
    }
}
impl<'ast> Visit<'ast> for Extractor {
    fn visit_item(&mut self, item: &'ast syn::Item) {
        use syn::Item::*;
        match item {
            Struct(i) => self.emit("Type", i.ident.to_string(), i),
            Enum(i) => self.emit("Type", i.ident.to_string(), i),
            Trait(i) => self.emit("Type", i.ident.to_string(), i),
            Type(i) => self.emit("Type", i.ident.to_string(), i),
            Mod(i) => self.emit("Module", i.ident.to_string(), i),
            Use(i) => self.emit(
                "IMPORTS",
                quote::ToTokens::to_token_stream(&i.tree).to_string(),
                i,
            ),
            _ => (),
        }
        visit::visit_item(self, item);
    }
    fn visit_item_fn(&mut self, i: &'ast syn::ItemFn) {
        let name = i.sig.ident.to_string();
        self.emit("Function", name.clone(), i);
        if matches!(i.vis, syn::Visibility::Public(_)) {
            self.emit("API", name.clone(), i);
        }
        let old = std::mem::replace(&mut self.owner, name);
        visit::visit_item_fn(self, i);
        self.owner = old;
    }
    fn visit_impl_item_fn(&mut self, i: &'ast syn::ImplItemFn) {
        let name = i.sig.ident.to_string();
        self.emit("Function", name.clone(), i);
        let old = std::mem::replace(&mut self.owner, name);
        visit::visit_impl_item_fn(self, i);
        self.owner = old;
    }
    fn visit_expr_call(&mut self, i: &'ast syn::ExprCall) {
        self.emit(
            "CALLS",
            quote::ToTokens::to_token_stream(&i.func).to_string(),
            i,
        );
        visit::visit_expr_call(self, i);
    }
    fn visit_expr_method_call(&mut self, i: &'ast syn::ExprMethodCall) {
        self.emit("CALLS", format!(".{}", i.method), i);
        visit::visit_expr_method_call(self, i);
    }
}
pub fn extract() -> anyhow::Result<()> {
    let source = std::io::read_to_string(std::io::stdin())?;
    let mut parser = Extractor::default();
    match syn::parse_file(&source) {
        Ok(file) => parser.visit_file(&file),
        Err(err) => parser.rows.push(json!([
            "Unresolved",
            err.to_string(),
            err.span().start().line,
            ""
        ])),
    }
    println!("{}", serde_json::to_string(&parser.rows)?);
    Ok(())
}
