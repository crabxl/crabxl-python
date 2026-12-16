use super::convert::{Phase, raise};
use crabxl::features::{CommentMention, Person, ThreadedComment};
use pyo3::prelude::*;
use pyo3::types::PyTuple;

fn text(value: &Bound<'_, PyAny>, name: &str) -> PyResult<Box<str>> {
    Ok(value.getattr(name)?.extract::<String>()?.into_boxed_str())
}

fn optional_text(value: &Bound<'_, PyAny>, name: &str) -> PyResult<Option<Box<str>>> {
    Ok(value
        .getattr(name)?
        .extract::<Option<String>>()?
        .map(String::into_boxed_str))
}

pub(super) fn person_from_python(value: &Bound<'_, PyAny>) -> PyResult<Person> {
    Ok(Person {
        id: text(value, "id")?,
        display_name: text(value, "display_name")?,
        user_id: optional_text(value, "user_id")?,
        provider_id: optional_text(value, "provider_id")?,
        ext_list: optional_text(value, "ext_list")?,
    })
}

fn mention_from_python(value: Bound<'_, PyAny>) -> PyResult<CommentMention> {
    Ok(CommentMention {
        mention_person_id: text(&value, "mention_person_id")?,
        mention_id: text(&value, "mention_id")?,
        start_index: value.getattr("start_index")?.extract()?,
        length: value.getattr("length")?.extract()?,
    })
}

pub(super) fn comment_from_python(value: &Bound<'_, PyAny>) -> PyResult<ThreadedComment> {
    let address = text(value, "address")?
        .parse()
        .map_err(|error| raise(value.py(), error, Phase::Edit))?;
    let mentions = value
        .getattr("mentions")?
        .extract::<Vec<Bound<'_, PyAny>>>()?
        .into_iter()
        .map(mention_from_python)
        .collect::<PyResult<_>>()?;
    Ok(ThreadedComment {
        address,
        id: text(value, "id")?,
        person_id: text(value, "person_id")?,
        text: text(value, "text")?,
        timestamp: optional_text(value, "timestamp")?,
        parent_id: optional_text(value, "parent_id")?,
        done: value.getattr("done")?.extract()?,
        mentions,
        ext_list: optional_text(value, "ext_list")?,
    })
}

pub(super) fn persons_to_python(
    py: Python<'_>,
    persons: Vec<Person>,
) -> PyResult<Bound<'_, PyTuple>> {
    let class = py.import("crabxl._features")?.getattr("Person")?;
    let records = persons
        .iter()
        .map(|person| {
            class.call1((
                person.id.as_ref(),
                person.display_name.as_ref(),
                person.user_id.as_deref(),
                person.provider_id.as_deref(),
                person.ext_list.as_deref(),
            ))
        })
        .collect::<PyResult<Vec<_>>>()?;
    PyTuple::new(py, records)
}

pub(super) fn comments_to_python(
    py: Python<'_>,
    comments: Vec<ThreadedComment>,
) -> PyResult<Bound<'_, PyTuple>> {
    let module = py.import("crabxl._features")?;
    let comment_class = module.getattr("ThreadedComment")?;
    let mention_class = module.getattr("CommentMention")?;
    let records = comments
        .iter()
        .map(|comment| {
            let mentions = comment
                .mentions
                .iter()
                .map(|mention| {
                    mention_class.call1((
                        mention.mention_person_id.as_ref(),
                        mention.mention_id.as_ref(),
                        mention.start_index,
                        mention.length,
                    ))
                })
                .collect::<PyResult<Vec<_>>>()?;
            comment_class.call1((
                comment.address.to_string(),
                comment.id.as_ref(),
                comment.person_id.as_ref(),
                comment.text.as_ref(),
                comment.timestamp.as_deref(),
                comment.parent_id.as_deref(),
                comment.done,
                PyTuple::new(py, mentions)?,
                comment.ext_list.as_deref(),
            ))
        })
        .collect::<PyResult<Vec<_>>>()?;
    PyTuple::new(py, records)
}
