//! Check a catalog before any work is spent on it, whether it comes from an app or from a file.

use std::collections::HashMap;
use std::sync::Arc;

use indexmap::IndexMap;

use crate::described::Described;
use crate::error::{Error, Result};
use crate::items::{group, Entry, Id, Item};
use crate::menu::ROOT;
use crate::text::{is_blank, on_one_line, quoted};

/// The items, or an error that names the first one that cannot be used.
pub fn checked(items: Vec<Item>) -> Result<Vec<Arc<Item>>> {
    let mut made = Vec::with_capacity(items.len());
    for (number, mut item) in items.into_iter().enumerate() {
        if is_blank(&item.id) || is_blank(&item.text) {
            return Err(Error::catalog(format!("Item {number} has an empty id or text.")));
        }
        let lead = item.variant_of.as_deref().unwrap_or_default();
        if item.id.starts_with(ROOT) || lead.starts_with(ROOT) {
            return Err(Error::catalog(format!(
                "Item {number}: IDs that start with '{ROOT}' are kept for categories."
            )));
        }
        // On one line, because the model gets names in numbered lists, one to a line.
        item.name = if is_blank(&item.name) { String::new() } else { on_one_line(&item.name) };
        made.push(Arc::new(item));
    }
    grouped(&made)?;
    Ok(made)
}

/// A variant points to the item it is a variant of, never to another variant.
pub fn check_variants<'a>(items: impl IntoIterator<Item = &'a Arc<Item>>) -> Result<()> {
    let lead_of: IndexMap<&Id, &Id> = items.into_iter().map(|item| (&item.id, item.entry_id())).collect();
    for (id, lead) in &lead_of {
        let above = lead_of.get(*lead).unwrap_or(lead);
        if above != lead {
            return Err(Error::catalog(format!(
                "{} is a variant of {}, which is a variant of {}. Both must point to the same item.",
                quoted(id),
                quoted(lead),
                quoted(above)
            )));
        }
    }
    Ok(())
}

/// An app that names a field for the type of its things should hear when none has it.
pub fn check_type(field: Option<&str>, items: &[Arc<Item>]) -> Result<()> {
    match field {
        Some(field) if !items.iter().any(|item| item.fields.contains_key(field)) => Err(Error::catalog(
            format!("No item has the field {}, which should say what type of thing it is.", quoted(field)),
        )),
        _ => Ok(()),
    }
}

/// The entries these items make, with variants together.
pub fn grouped(items: &[Arc<Item>]) -> Result<Vec<Arc<Entry>>> {
    Ok(group(items.iter().map(|item| &**item))?.into_iter().map(Arc::new).collect())
}

/// Every entry by ID, with its descriptors in the text.
pub fn entries_of(items: &[Arc<Item>], described: Option<&Described>) -> Result<IndexMap<Id, Arc<Entry>>> {
    let entries = grouped(items)?;
    let entries = described.map_or_else(|| entries.clone(), |described| described.enrich(&entries));
    Ok(entries.into_iter().map(|entry| (entry.id.clone(), entry)).collect())
}

/// The entries by ID.
pub fn by_id(entries: &[Arc<Entry>]) -> HashMap<&Id, &Arc<Entry>> {
    entries.iter().map(|entry| (&entry.id, entry)).collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::toys::item;

    #[test]
    fn what_cannot_be_used_is_named() {
        let problem = |items: Vec<Item>| checked(items).unwrap_err().message;
        assert_eq!(problem(vec![item("a"), item(" ")]), "Item 1 has an empty id or text.");
        assert!(problem(vec![item("menu:1")]).contains("kept for categories"));
        assert_eq!(problem(vec![item("a"), item("a")]), "Two items share the id 'a'.");
    }

    #[test]
    fn a_name_stays_on_one_line() {
        let two = Item { name: "Oak\r\nTable\n".into(), ..item("a") };
        assert_eq!(checked(vec![two]).unwrap()[0].name, "Oak Table");
    }

    #[test]
    fn a_variant_of_a_variant_is_refused() {
        let of = |id: &str, lead: &str| Arc::new(Item { variant_of: Some(lead.into()), ..item(id) });
        assert!(check_variants(&[of("b", "a"), of("c", "b")]).is_err());
        assert!(check_variants(&[Arc::new(item("a")), of("b", "a"), of("c", "a")]).is_ok());
    }
}
