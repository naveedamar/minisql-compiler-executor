(() => {
  "use strict";

  const keywords = new Set(
    "SELECT FROM WHERE ORDER BY LIMIT AND OR NOT ASC DESC AS EXPLAIN TRUE FALSE NULL".split(" ")
  );
  const pattern = /(?<comment>--[^\r\n]*)|(?<string>'(?:''|[^'])*(?:'|$)|"(?:""|[^"])*(?:"|$))|(?<number>(?:\p{Nd}+(?:\.\p{Nd}*)?|\.\p{Nd}+))|(?<word>[\p{L}_][\p{L}\p{N}_]*)|(?<operator><=|>=|!=|<>|[=<>+\-*/%(),;])|(?<plain>\s+|.)/gsu;

  function sqlTokens(source) {
    return Array.from(source.matchAll(pattern), match => {
      let kind = Object.keys(match.groups).find(name => match.groups[name] !== undefined);
      if (kind === "word" && keywords.has(match[0].toUpperCase())) kind = "keyword";
      return { kind, value: match[0], start: match.index };
    });
  }

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, char => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    })[char]);
  }

  function sourceOffset(source, line, column) {
    if (!Number.isInteger(line) || !Number.isInteger(column) || line < 1 || column < 1) return null;
    const lines = source.split("\n");
    if (line > lines.length) return null;
    return lines.slice(0, line - 1).reduce((total, text) => total + text.length + 1, 0) +
      Array.from(lines[line - 1]).slice(0, column - 1).join("").length;
  }

  function matchingBrackets(tokens, caret) {
    const stack = [];
    const pairs = new Map();
    const brackets = new Set();
    for (const token of tokens) {
      if (token.kind !== "operator") continue;
      if (token.value === "(") {
        stack.push(token.start);
        brackets.add(token.start);
      } else if (token.value === ")") {
        brackets.add(token.start);
        if (stack.length) {
          const open = stack.pop();
          pairs.set(open, token.start);
          pairs.set(token.start, open);
        }
      }
    }
    const nearby = brackets.has(caret - 1) ? caret - 1 : caret;
    return pairs.has(nearby) ? new Set([nearby, pairs.get(nearby)]) : new Set();
  }

  function paint(source, tokens, brackets, diagnostic, selection) {
    const lineEnd = diagnostic === null ? null : source.indexOf("\n", diagnostic);
    let showsDiagnostic = false;
    const markup = tokens.map(token => {
      const classes = ["sql-" + token.kind];
      if (brackets.has(token.start)) classes.push("matched");
      if (diagnostic !== null && token.start <= diagnostic &&
          diagnostic < token.start + token.value.length && !showsDiagnostic) {
        const index = diagnostic - token.start;
        const glyph = Array.from(token.value.slice(index))[0];
        const isWithinToken = index === 0 && token.kind !== "plain";
        const end = isWithinToken
          ? (lineEnd < 0 ? token.value.length : Math.min(token.value.length, lineEnd - token.start))
          : index + (glyph === "\n" ? 0 : glyph.length);
        const marked = token.value.slice(index, end) || " ";
        showsDiagnostic = true;
        return '<span class="' + classes.join(" ") + '">' + escapeHtml(token.value.slice(0, index)) +
          '<span class="diagnostic-range">' + escapeHtml(marked) + '</span>' +
          escapeHtml(token.value.slice(end)) + '</span>';
      }
      let content = escapeHtml(token.value);
      if (selection && selection.start < token.start + token.value.length && selection.end > token.start) {
        const start = Math.max(0, selection.start - token.start);
        const end = Math.min(token.value.length, selection.end - token.start);
        content = escapeHtml(token.value.slice(0, start)) + '<span class="source-range">' +
          escapeHtml(token.value.slice(start, end)) + '</span>' + escapeHtml(token.value.slice(end));
      }
      return '<span class="' + classes.join(" ") + '">' + content + '</span>';
    }).join("");
    if (diagnostic !== null && !showsDiagnostic) return markup + '<span class="diagnostic-range"> </span>';
    return markup + (selection?.start === source.length ? '<span class="source-range"> </span>' : " ");
  }

  function indentation(source, start, end) {
    const before = source.slice(0, start);
    const line = before.slice(before.lastIndexOf("\n") + 1);
    const indent = /^[ \t]*/.exec(line)[0];
    const tokens = sqlTokens(line).filter(token => !["plain", "comment"].includes(token.kind));
    const opens = tokens.reduce((count, token) => {
      if (token.kind !== "operator") return count;
      if (token.value === "(") return count + 1;
      return token.value === ")" ? count - 1 : count;
    }, 0);
    const next = "\n" + indent + (opens > 0 ? "  " : "");
    const text = opens > 0 && /^\s*\)/.test(source.slice(end).split("\n")[0]) ? next + "\n" + indent : next;
    return { text, caret: start + next.length };
  }

  class Editor {
    constructor(input, display, gutter, position) {
      Object.assign(this, { input, display, gutter, position });
      this.diagnostic = null;
      this.sourceSelection = null;
      this.source = null;
      this.markup = null;
      this.gutterKey = null;
      input.addEventListener("input", () => {
        this.diagnostic = null;
        this.sourceSelection = null;
        this.draw();
      });
      for (const event of ["click", "keyup", "select", "focus"]) {
        input.addEventListener(event, () => this.draw());
      }
      input.addEventListener("scroll", () => this.syncScroll());
      input.addEventListener("keydown", event => {
        if (event.key !== "Enter" || event.ctrlKey || event.metaKey || event.altKey ||
            event.shiftKey || event.isComposing) return;
        event.preventDefault();
        const start = input.selectionStart;
        const next = indentation(input.value, start, input.selectionEnd);
        if (next.text === "\n") {
          this.insertText(next.text);
          return;
        }
        this.insertText(next.text, next.caret);
      });
      this.draw();
    }

    insertText(text, caret) {
      // A native editing command retains the browser's undo history where supported.
      if (!document.execCommand || !document.execCommand("insertText", false, text)) {
        this.input.setRangeText(text, this.input.selectionStart, this.input.selectionEnd, "end");
        this.input.dispatchEvent(new Event("input", { bubbles: true }));
      }
      if (caret !== undefined) this.input.setSelectionRange(caret, caret);
      this.draw();
    }

    syncScroll() {
      const x = -this.input.scrollLeft + "px";
      const y = -this.input.scrollTop + "px";
      this.display.style.setProperty("--scroll-x", x);
      this.display.style.setProperty("--scroll-y", y);
      this.gutter.style.setProperty("--scroll-y", y);
    }

    draw() {
      const { value, selectionStart } = this.input;
      if (this.source !== value) {
        this.source = value;
        this.tokens = sqlTokens(value);
      }
      const prefix = value.slice(0, selectionStart).split("\n");
      const line = prefix.length;
      const column = Array.from(prefix.at(-1)).length + 1;
      const lines = value.split("\n").length;
      const key = lines + ":" + line;
      if (this.gutterKey !== key) {
        this.gutter.innerHTML = '<div class="gutter-lines">' + Array.from({ length: lines }, (_, index) =>
          (index + 1 === line ? '<span class="active-line">' : "<span>") + (index + 1) + "</span>"
        ).join("") + "</div>";
        this.gutterKey = key;
      }
      const markup = paint(value, this.tokens, matchingBrackets(this.tokens, selectionStart), this.diagnostic, this.sourceSelection);
      if (this.markup !== markup) {
        this.display.innerHTML = '<span class="code-lines">' + markup + "</span>";
        this.markup = markup;
      }
      this.position.textContent = "Ln " + line + ", Col " + column;
      this.syncScroll();
    }

    setValue(value) {
      this.input.value = value;
      this.input.setSelectionRange(0, 0);
      this.input.scrollTop = 0;
      this.input.scrollLeft = 0;
      this.input.dispatchEvent(new Event("input", { bubbles: true }));
    }

    showDiagnostic(line, column) {
      const offset = sourceOffset(this.input.value, line, column);
      if (offset === null && this.diagnostic === null) return;
      this.diagnostic = offset;
      if (this.diagnostic !== null) this.reveal(line, column);
      this.draw();
    }

    highlightSource(line, column, lexeme = "") {
      const start = sourceOffset(this.input.value, line, column);
      this.sourceSelection = start === null ? null : { start, end: start + lexeme.length };
      if (start !== null) this.reveal(line, column);
      this.draw();
    }

    reveal(line, column) {
      const style = getComputedStyle(this.input);
      const height = parseFloat(style.lineHeight) || 24;
      const top = (line - 1) * height;
      if (top < this.input.scrollTop || top + height > this.input.scrollTop + this.input.clientHeight) {
        this.input.scrollTop = Math.max(0, top - height);
      }
      const left = (column - 1) * (parseFloat(style.fontSize) * 0.61 || 8);
      if (left < this.input.scrollLeft || left + 16 > this.input.scrollLeft + this.input.clientWidth) {
        this.input.scrollLeft = Math.max(0, left - 24);
      }
    }
  }

  window.MiniSQLEditor = { Editor, escapeHtml, sqlTokens, sourceOffset, matchingBrackets, paint, indentation };
})();
