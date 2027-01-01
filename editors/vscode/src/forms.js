// Finds the forms in Taro source, for the commands that evaluate one. Follows the lexical rules
// of src/reader.luau, but reads past errors, since the rest of a file may be half-written.

const closers = { "(": ")", "[": "]", "{": "}" };
const space = /\s/;

/**
 * @typedef {{start: number, end: number, items: Form[]}} Form Offsets into the text; `items` are
 *   the forms inside brackets. The marks before a form, as in `(a), are part of it.
 */

/**
 * The top-level forms of `text`. A form that is not closed is left out, but not those inside it.
 * @param {string} text
 * @returns {Form[]}
 */
function readForms(text) {
  const root = { items: [] };
  const stack = [root];
  let at = 0;
  let marks = -1; // where the marks before the next form start, or -1
  const add = (start, end) => {
    const form = { start: marks < 0 ? start : marks, end, items: [] };
    marks = -1;
    stack.at(-1).items.push(form);
    return form;
  };
  if (text.startsWith("#!")) {
    at = lineEnd(text, 0);
  }
  while (at < text.length) {
    const start = at;
    const ch = text[at];
    at += 1;
    if (space.test(ch)) {
      continue;
    } else if (ch === ";") {
      at = lineEnd(text, at);
    } else if ("'`,".includes(ch) || (ch === "#" && /[^\s)\]};]/.test(text[at] ?? " "))) {
      marks = marks < 0 ? start : marks;
      if (ch === "," && text[at] === "@") {
        at += 1;
      }
    } else if (closers[ch]) {
      const form = add(start, -1);
      form.closer = closers[ch];
      stack.push(form);
    } else if (")]}".includes(ch)) {
      marks = -1;
      // A bracket that closes no open form is skipped; one that closes an outer form also ends
      // the unclosed forms inside it.
      const open = lastIndex(stack, (form) => form.closer === ch);
      if (open > 0) {
        stack[open].end = at;
        dropUnclosed(stack, open + 1);
        stack.length = open;
      }
    } else if (ch === '"') {
      while (at < text.length && text[at] !== '"') {
        at += text[at] === "\\" ? 2 : 1;
      }
      at = Math.min(at + 1, text.length);
      add(start, at);
    } else {
      let angles = 0;
      while (at < text.length && !/[\s()[\]{};"'`]/.test(text[at]) && !(text[at] === "," && angles === 0)) {
        angles += text[at] === "<" ? 1 : text[at] === ">" && angles > 0 ? -1 : 0;
        at += 1;
      }
      add(start, at);
    }
  }
  dropUnclosed(stack, 1);
  return root.items;
}

function lineEnd(text, at) {
  const end = text.indexOf("\n", at);
  return end < 0 ? text.length : end;
}

// Puts the items of the forms in `stack` from `first` on in place of those forms, each of which
// is the last item of the one before.
function dropUnclosed(stack, first) {
  for (let depth = stack.length - 1; depth >= first; depth -= 1) {
    const { items } = stack[depth - 1];
    items.pop();
    stack[depth].items.forEach((form) => items.push(form));
  }
}

// As Array.prototype.findLastIndex, which Node 16, in older remote hosts, does not have.
function lastIndex(items, matches) {
  let at = items.length - 1;
  while (at >= 0 && !matches(items[at])) {
    at -= 1;
  }
  return at;
}

/**
 * The form to evaluate at `offset`: the innermost one that ends there, or else starts there or
 * holds it. Between top-level forms, the one before `offset`.
 * @param {string} text
 * @param {number} offset
 * @returns {Form | undefined}
 */
function formAt(text, offset) {
  let found;
  let items = readForms(text);
  for (;;) {
    const next = items.find((form) => form.end === offset)
      ?? items.find((form) => form.start <= offset && offset < form.end);
    if (!next) {
      return found ?? items[lastIndex(items, (form) => form.end < offset)];
    }
    found = next;
    // At an edge of a form, that form is meant and not one inside it.
    if (offset === next.start || offset === next.end) {
      return found;
    }
    items = next.items;
  }
}

/**
 * The top-level form at `offset`, or the one before it.
 * @param {string} text
 * @param {number} offset
 * @returns {Form | undefined}
 */
function topLevelFormAt(text, offset) {
  const forms = readForms(text);
  return forms.find((form) => form.start <= offset && offset <= form.end)
    ?? forms[lastIndex(forms, (form) => form.end < offset)];
}

/**
 * The outermost of `forms`, or of the forms in them, that starts at `offset`.
 * @param {Form[]} forms
 * @param {number} offset
 * @returns {Form | undefined}
 */
function formFrom(forms, offset) {
  for (;;) {
    const next = forms.find((form) => form.start <= offset && offset < form.end);
    if (!next || next.start === offset) {
      return next;
    }
    forms = next.items;
  }
}

module.exports = { readForms, formAt, formFrom, topLevelFormAt };
