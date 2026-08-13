//! Umbra native VM executor.
//!
//! A PyO3 extension that mirrors `core.vm`: the same bytecode, the same
//! opcode/sub-op encodes and the same observable semantics, so that protected
//! modules run identically whether they resolve `umbra_runtime` to this native
//! extension or to the pure-Python reference interpreter.

use std::collections::HashMap;

use pyo3::exceptions::{PyRuntimeError, PyTypeError};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyBytes, PyDict, PyList, PyModule, PySet, PyTuple};

fn i16_at(code: &[u8], offset: usize) -> i16 {
    i16::from_be_bytes([code[offset], code[offset + 1]])
}

fn pop<'py>(stack: &mut Vec<Bound<'py, PyAny>>) -> Bound<'py, PyAny> {
    stack.pop().expect("umbra: empty operand stack")
}

fn truthy(value: &Bound<'_, PyAny>) -> PyResult<bool> {
    value.is_truthy()
}

fn binary<'py>(
    py: Python<'py>,
    sub: u8,
    lhs: &Bound<'py, PyAny>,
    rhs: &Bound<'py, PyAny>,
) -> PyResult<Bound<'py, PyAny>> {
    match sub {
        0x01 => lhs.add(rhs),
        0x02 => lhs.sub(rhs),
        0x03 => lhs.mul(rhs),
        0x04 => lhs.div(rhs),
        0x05 => lhs.floor_div(rhs),
        0x06 => lhs.rem(rhs),
        0x07 => lhs.pow(rhs, py.None()),
        0x08 => lhs.bitand(rhs),
        0x09 => lhs.bitor(rhs),
        0x0A => lhs.bitxor(rhs),
        0x0B => lhs.lshift(rhs),
        0x0C => lhs.rshift(rhs),
        other => Err(PyRuntimeError::new_err(format!(
            "umbra: unknown binary sub-op 0x{other:02x}"
        ))),
    }
}

#[pyclass(module = "umbra_runtime")]
struct UmbraFunction {
    name: String,
    argnames: Vec<String>,
    vararg: Option<String>,
    kwarg: Option<String>,
    consts: Vec<PyObject>,
    names: Vec<String>,
    bytecode: Vec<u8>,
    local_count: usize,
    module_globals: Py<PyDict>,
}

impl UmbraFunction {
    fn bind<'a>(
        &self,
        py: Python<'a>,
        args: &Bound<'a, PyTuple>,
        kwargs: &mut HashMap<String, PyObject>,
    ) -> PyResult<Vec<Bound<'a, PyAny>>> {
        let number = self.argnames.len();
        let given = args.len();
        if given > number && self.vararg.is_none() {
            let plural = if number == 1 { "" } else { "s" };
            return Err(PyTypeError::new_err(format!(
                "{}() takes {} positional argument{} but {} were given",
                self.name, number, plural, given
            )));
        }
        let mut locals: Vec<Bound<'_, PyAny>> =
            (0..self.local_count).map(|_| py.None().into_bound(py).into_any()).collect();
        for (index, name) in self.argnames.iter().enumerate() {
            if index < given {
                locals[index] = args.get_item(index)?.into_any();
            } else if let Some(value) = kwargs.remove(name) {
                locals[index] = value.into_bound(py).into_any();
            } else {
                return Err(PyTypeError::new_err(format!(
                    "{}() missing required argument: {name:?}",
                    self.name
                )));
            }
        }
        if self.vararg.is_some() {
            let slot = number;
            let rest: Vec<PyObject> = args
                .iter()
                .skip(number)
                .map(|item| item.unbind())
                .collect();
            locals[slot] = PyTuple::new_bound(py, rest).into_any();
            if self.kwarg.is_some() {
                locals[slot + 1] = self.remaining_kwargs(py, kwargs)?.into_any();
            }
        } else if self.kwarg.is_some() {
            locals[number] = self.remaining_kwargs(py, kwargs)?.into_any();
        } else if let Some(first) = kwargs.keys().next() {
            return Err(PyTypeError::new_err(format!(
                "{}() got an unexpected keyword argument {first:?}",
                self.name
            )));
        }
        Ok(locals)
    }

    fn remaining_kwargs<'a>(
        &self,
        py: Python<'a>,
        kwargs: &mut HashMap<String, PyObject>,
    ) -> PyResult<Bound<'a, PyDict>> {
        let dict = PyDict::new_bound(py);
        for (key, value) in kwargs.drain() {
            dict.set_item(key, value)?;
        }
        Ok(dict)
    }

    fn run(
        &self,
        py: Python<'_>,
        args: &Bound<'_, PyTuple>,
        kwargs: &Bound<'_, PyDict>,
    ) -> PyResult<PyObject> {
        let mut kwmap: HashMap<String, PyObject> = HashMap::new();
        for (key, value) in kwargs.iter() {
            let name: String = key.extract()?;
            kwmap.insert(name, value.unbind());
        }
        let mut locals = self.bind(py, args, &mut kwmap)?;
        let mut stack: Vec<Bound<'_, PyAny>> = Vec::new();
        let globals = self.module_globals.bind(py);
        let builtins: Bound<'_, PyModule> = py.import_bound("builtins")?;
        let code = &self.bytecode;
        let mut ip = 0usize;

        loop {
            let op = code[ip];
            ip += 1;
            match op {
                0x00 => {}
                0x10 => {
                    let index = ((code[ip] as usize) << 8) | code[ip + 1] as usize;
                    ip += 2;
                    stack.push(self.consts[index].clone_ref(py).into_bound(py).into_any());
                }
                0x11 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    stack.push(locals[index].clone());
                }
                0x12 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    locals[index] = pop(&mut stack);
                }
                0x13 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    let name = self.names[index].as_str();
                    match globals.get_item(name)? {
                        Some(value) => stack.push(value.into_any()),
                        None => stack.push(builtins.getattr(name)?.into_any()),
                    }
                }
                0x14 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    globals.set_item(&self.names[index], pop(&mut stack))?;
                }
                0x15 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    let target = pop(&mut stack);
                    stack.push(target.getattr(self.names[index].as_str())?);
                }
                0x16 => {
                    let index = code[ip] as usize;
                    ip += 1;
                    let target = pop(&mut stack);
                    let value = pop(&mut stack);
                    target.setattr(self.names[index].as_str(), value)?;
                }
                0x17 => {
                    let key = pop(&mut stack);
                    let container = pop(&mut stack);
                    stack.push(container.get_item(key)?);
                }
                0x18 => {
                    let key = pop(&mut stack);
                    let container = pop(&mut stack);
                    let value = pop(&mut stack);
                    container.set_item(key, value)?;
                }
                0x20 => {
                    let sub = code[ip];
                    ip += 1;
                    let rhs = pop(&mut stack);
                    let lhs = pop(&mut stack);
                    stack.push(binary(py, sub, &lhs, &rhs)?);
                }
                0x21 => {
                    let sub = code[ip];
                    ip += 1;
                    let value = pop(&mut stack);
                    stack.push(match sub {
                        0x01 => value.pos()?,
                        0x02 => value.neg()?,
                        0x03 => PyBool::new_bound(py, !truthy(&value)?).to_owned().into_any(),
                        0x04 => value.call_method0("__invert__")?,
                        other => {
                            return Err(PyRuntimeError::new_err(format!(
                                "umbra: unknown unary sub-op 0x{other:02x}"
                            )))
                        }
                    });
                }
                0x22 => {
                    let sub = code[ip];
                    ip += 1;
                    let rhs = pop(&mut stack);
                    let lhs = pop(&mut stack);
                    let result = match sub {
                        0x01 => lhs.eq(&rhs)?,
                        0x02 => lhs.ne(&rhs)?,
                        0x03 => lhs.lt(&rhs)?,
                        0x04 => lhs.le(&rhs)?,
                        0x05 => lhs.gt(&rhs)?,
                        0x06 => lhs.ge(&rhs)?,
                        0x07 => lhs.is(&rhs),
                        0x08 => !lhs.is(&rhs),
                        0x09 => rhs.contains(&lhs)?,
                        0x0A => !rhs.contains(&lhs)?,
                        other => {
                            return Err(PyRuntimeError::new_err(format!(
                                "umbra: unknown compare sub-op 0x{other:02x}"
                            )))
                        }
                    };
                    stack.push(PyBool::new_bound(py, result).to_owned().into_any());
                }
                0x30 => {
                    let number = code[ip] as usize;
                    ip += 1;
                    let mut call_args = Vec::with_capacity(number);
                    for _ in 0..number {
                        call_args.push(pop(&mut stack));
                    }
                    call_args.reverse();
                    let func = pop(&mut stack);
                    let tuple = PyTuple::new_bound(py, call_args);
                    stack.push(func.call(&tuple, None)?);
                }
                0x31 => {
                    let nargs = code[ip] as usize;
                    ip += 2; // skip positional and keyword counts
                    let kwdict = pop(&mut stack);
                    let kwdict = kwdict.downcast::<PyDict>()?;
                    let mut call_args = Vec::with_capacity(nargs);
                    for _ in 0..nargs {
                        call_args.push(pop(&mut stack));
                    }
                    call_args.reverse();
                    let func = pop(&mut stack);
                    let tuple = PyTuple::new_bound(py, call_args);
                    stack.push(func.call(&tuple, Some(kwdict))?);
                }
                0x40 => {
                    return Ok(pop(&mut stack).unbind());
                }
                0x50 => {
                    let delta = i16_at(code, ip) as isize;
                    ip += 2;
                    ip = (ip as isize + delta) as usize;
                }
                0x51 => {
                    let delta = i16_at(code, ip) as isize;
                    ip += 2;
                    if !truthy(&pop(&mut stack))? {
                        ip = (ip as isize + delta) as usize;
                    }
                }
                0x52 => {
                    let delta = i16_at(code, ip) as isize;
                    ip += 2;
                    if truthy(&pop(&mut stack))? {
                        ip = (ip as isize + delta) as usize;
                    }
                }
                0x53 => {
                    let delta = i16_at(code, ip) as isize;
                    ip += 2;
                    if !truthy(stack.last().expect("umbra: empty stack"))? {
                        ip = (ip as isize + delta) as usize;
                    } else {
                        pop(&mut stack);
                    }
                }
                0x54 => {
                    let delta = i16_at(code, ip) as isize;
                    ip += 2;
                    if truthy(stack.last().expect("umbra: empty stack"))? {
                        ip = (ip as isize + delta) as usize;
                    } else {
                        pop(&mut stack);
                    }
                }
                0x60 => {
                    pop(&mut stack);
                }
                0x61 => {
                    let top = stack.last().expect("umbra: empty stack").clone();
                    stack.push(top);
                }
                0x62 => {
                    let a = pop(&mut stack);
                    let b = pop(&mut stack);
                    stack.push(a);
                    stack.push(b);
                }
                0x70 => {
                    let count = code[ip] as usize;
                    ip += 1;
                    let mut items = Vec::with_capacity(count);
                    for _ in 0..count {
                        items.push(pop(&mut stack));
                    }
                    items.reverse();
                    stack.push(PyList::new_bound(py, items).into_any());
                }
                0x71 => {
                    let count = code[ip] as usize;
                    ip += 1;
                    let mut items = Vec::with_capacity(count);
                    for _ in 0..count {
                        items.push(pop(&mut stack));
                    }
                    items.reverse();
                    stack.push(PyTuple::new_bound(py, items).into_any());
                }
                0x72 => {
                    let count = code[ip] as usize;
                    ip += 1;
                    let mut pairs: Vec<(Bound<'_, PyAny>, Bound<'_, PyAny>)> =
                        Vec::with_capacity(count);
                    for _ in 0..count {
                        let value = pop(&mut stack);
                        let key = pop(&mut stack);
                        pairs.push((key, value));
                    }
                    pairs.reverse();
                    let dict = PyDict::new_bound(py);
                    for (key, value) in pairs {
                        dict.set_item(key, value)?;
                    }
                    stack.push(dict.into_any());
                }
                0x73 => {
                    let count = code[ip] as usize;
                    ip += 1;
                    let mut items = Vec::with_capacity(count);
                    for _ in 0..count {
                        items.push(pop(&mut stack));
                    }
                    items.reverse();
                    let set = PySet::empty_bound(py)?;
                    for item in items {
                        set.add(item)?;
                    }
                    stack.push(set.into_any());
                }
                0x74 => {
                    let count = code[ip] as usize;
                    ip += 1;
                    let sequence = pop(&mut stack);
                    let mut items: Vec<Bound<'_, PyAny>> = Vec::new();
                    for item in sequence.iter()? {
                        items.push(item?);
                    }
                    let _ = count;
                    for item in items.into_iter().rev() {
                        stack.push(item);
                    }
                }
                other => {
                    return Err(PyRuntimeError::new_err(format!(
                        "umbra: unknown opcode 0x{other:02x}"
                    )));
                }
            }
        }
    }
}

#[pyfunction]
#[pyo3(signature = (name, argnames, vararg, kwarg, consts, names, bytecode, local_count, module_globals))]
fn make_function(
    _py: Python<'_>,
    name: String,
    argnames: &Bound<'_, PyTuple>,
    vararg: Option<String>,
    kwarg: Option<String>,
    consts: &Bound<'_, PyTuple>,
    names: &Bound<'_, PyTuple>,
    bytecode: &Bound<'_, PyBytes>,
    local_count: usize,
    module_globals: Bound<'_, PyDict>,
) -> PyResult<UmbraFunction> {
    let argnames: Vec<String> = argnames.extract()?;
    let names: Vec<String> = names.extract()?;
    let consts: Vec<PyObject> = consts.iter().map(|item| item.unbind()).collect();
    Ok(UmbraFunction {
        name,
        argnames,
        vararg,
        kwarg,
        consts,
        names,
        bytecode: bytecode.as_bytes().to_vec(),
        local_count,
        module_globals: module_globals.unbind(),
    })
}

#[pymethods]
    impl UmbraFunction {
        #[pyo3(signature = (*args, **kwargs))]
        fn __call__(
            &self,
            py: Python<'_>,
            args: &Bound<'_, PyTuple>,
            kwargs: Option<&Bound<'_, PyDict>>,
        ) -> PyResult<PyObject> {
        let kwargs = match kwargs {
            Some(kwargs) => kwargs.clone(),
            None => PyDict::new_bound(py),
        };
        self.run(py, args, &kwargs)
    }
}

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<UmbraFunction>()?;
    m.add_function(wrap_pyfunction!(make_function, m)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::UmbraFunction;
    use pyo3::prelude::*;
    use pyo3::types::{PyDict, PyTuple};

    fn function(
        py: Python<'_>,
        argnames: Vec<String>,
        consts: Vec<PyObject>,
        names: Vec<String>,
        bytecode: Vec<u8>,
        local_count: usize,
    ) -> PyResult<UmbraFunction> {
        let globals = PyDict::new_bound(py).unbind();
        Ok(UmbraFunction {
            name: "f".into(),
            argnames,
            vararg: None,
            kwarg: None,
            consts,
            names,
            bytecode,
            local_count,
            module_globals: globals,
        })
    }

    fn run(py: Python<'_>, function: &UmbraFunction, args: Vec<PyObject>) -> PyResult<PyObject> {
        let tuple = PyTuple::new_bound(py, args);
        let kwargs = PyDict::new_bound(py);
        function.run(py, &tuple, &kwargs)
    }

    fn init() {
        use std::sync::Once;
        static START: Once = Once::new();
        START.call_once(pyo3::prepare_freethreaded_python);
    }

    #[test]
    fn arithmetic_and_return() {
        init();
        Python::with_gil(|py| -> PyResult<()> {
            let fn_ = function(
                py,
                vec!["a".into(), "b".into()],
                vec![2.to_object(py), 3.to_object(py)],
                vec![],
                vec![
                    0x11, 0x00, 0x11, 0x01, 0x20, 0x03, 0x10, 0x00, 0x01, 0x20, 0x02, 0x40,
                ],
                2,
            )?;
            let result = run(
                py,
                &fn_,
                vec![3.to_object(py), 4.to_object(py)],
            )?;
            assert_eq!(result.extract::<i64>(py)?, 3 * 4 - 3);
            Ok(())
        })
        .unwrap();
    }

    #[test]
    fn conditional_and_return() {
        init();
        Python::with_gil(|py| -> PyResult<()> {
            let fn_ = function(
                py,
                vec!["a".into()],
                vec![0.to_object(py), 1.to_object(py)],
                vec![],
                // if a >= 1: return 1 else return 0
                vec![
                    0x11, 0x00, 0x10, 0x00, 0x01, 0x22, 0x06, 0x51, 0x00, 0x05, //
                    0x10, 0x00, 0x01, 0x40, 0x00, 0x10, 0x00, 0x00, 0x40,
                ],
                1,
            )?;
            let result = run(py, &fn_, vec![0.to_object(py)])?;
            assert_eq!(result.extract::<i64>(py)?, 0);
            let result = run(py, &fn_, vec![2.to_object(py)])?;
            assert_eq!(result.extract::<i64>(py)?, 1);
            Ok(())
        })
        .unwrap();
    }
}