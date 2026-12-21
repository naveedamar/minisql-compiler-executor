(() => {
  "use strict";

  const { escapeHtml } = window.MiniSQLEditor;
  const NODE_WIDTH = 148;
  const NODE_HEIGHT = 62;
  const HORIZONTAL_STEP = 170;
  const VERTICAL_STEP = 106;
  const PADDING = 20;

  function pathKey(path) {
    return ["$", ...path].join(".");
  }

  function indexTree(ast) {
    const index = new Map();

    function visit(raw, path, parent, field, depth) {
      const key = pathKey(path);
      const entry = { key, raw, parent, field, depth, children: [], fields: {} };
      index.set(key, entry);
      const relationOrder = ["columns", "where", "order_by", "expr", "left", "right", "operand"];
      for (const name of relationOrder) {
        const value = raw[name];
        if (value?.node) {
          entry.children.push(visit(value, [...path, name], key, name, depth + 1));
        } else if (Array.isArray(value)) {
          value.forEach((child, index) => {
            if (child?.node) entry.children.push(visit(child, [...path, name, index], key, name + " [" + (index + 1) + "]", depth + 1));
          });
        }
      }
      for (const [name, value] of Object.entries(raw)) {
        if (!value?.node && !Array.isArray(value) && name !== "node") entry.fields[name] = value;
      }
      return key;
    }

    if (ast) visit(ast, [], null, "root", 0);
    return index;
  }

  function comparisonPaths(bound, optimized, steps = []) {
    if (!bound || !optimized || !steps.length) return new Set();
    const before = indexTree(bound);
    const after = indexTree(optimized);
    const changed = new Set(steps.map(step => pathKey(step.path)));
    for (const key of new Set([...before.keys(), ...after.keys()])) {
      const previous = before.get(key);
      const next = after.get(key);
      if (previous?.raw.node !== next?.raw.node ||
          JSON.stringify(previous?.fields) !== JSON.stringify(next?.fields)) changed.add(key);
    }
    return changed;
  }

  function layoutTree(index, collapsed) {
    if (!index.size) return { nodes: [], width: 0, height: 0 };
    let leaf = 0;
    let maxDepth = 0;
    const nodes = [];

    function position(key) {
      const entry = index.get(key);
      const node = { ...entry, y: PADDING + entry.depth * VERTICAL_STEP };
      nodes.push(node);
      maxDepth = Math.max(maxDepth, entry.depth);
      const children = collapsed.has(key) ? [] : entry.children;
      if (children.length) {
        const centers = children.map(position);
        node.x = (centers[0] + centers.at(-1)) / 2;
      } else {
        node.x = PADDING + NODE_WIDTH / 2 + leaf++ * HORIZONTAL_STEP;
      }
      return node.x;
    }

    position("$");
    return {
      nodes,
      width: PADDING * 2 + NODE_WIDTH + (leaf - 1) * HORIZONTAL_STEP,
      height: PADDING * 2 + NODE_HEIGHT + maxDepth * VERTICAL_STEP,
    };
  }

  function displayNode(entry) {
    const { raw, field } = entry;
    switch (raw.node) {
      case "SelectStmt": return ["statement", "SELECT", raw.table];
      case "SelectItem": return ["expression", "Projection", raw.alias ? "AS " + raw.alias : field];
      case "OrderByItem": return ["expression", "Sort key", raw.direction];
      case "BinaryOp":
      case "UnaryOp": return ["operator", raw.op, raw.node === "BinaryOp" ? "Binary operator" : "Unary operator"];
      case "Identifier": return ["identifier", raw.name, "Identifier"];
      case "Literal": return ["literal", raw.value === null ? "NULL" : String(raw.value), raw.type + " literal"];
      default: return ["expression", raw.node === "Star" ? "*" : raw.node, raw.node];
    }
  }

  class AstTree {
    constructor(byId) {
      this.byId = byId;
      this.viewport = byId("ast-viewport");
      this.surface = byId("ast-surface");
      this.index = new Map();
      this.collapsed = new Set();
      this.changed = new Set();
      this.scale = 1;
      this.selected = "$";
      this.surface.addEventListener("click", event => {
        const button = event.target.closest?.("[data-node-index]");
        if (button) this.select(this.layout.nodes[Number(button.dataset.nodeIndex)].key, true);
      });
      this.surface.addEventListener("keydown", event => this.navigate(event));
      this.viewport.addEventListener("pointerdown", event => {
        if (event.pointerType === "touch" || event.button !== 0 || event.target.closest?.("button")) return;
        this.drag = { id: event.pointerId, x: event.clientX, y: event.clientY,
          left: this.viewport.scrollLeft, top: this.viewport.scrollTop };
        this.viewport.setPointerCapture(event.pointerId);
      });
      this.viewport.addEventListener("pointermove", event => {
        if (this.drag?.id !== event.pointerId) return;
        this.viewport.scrollLeft = this.drag.left + this.drag.x - event.clientX;
        this.viewport.scrollTop = this.drag.top + this.drag.y - event.clientY;
      });
      this.viewport.addEventListener("lostpointercapture", () => { this.drag = null; });
      byId("ast-zoom-in").addEventListener("click", () => this.zoom(1.25));
      byId("ast-zoom-out").addEventListener("click", () => this.zoom(0.8));
      byId("ast-branch").addEventListener("click", () => this.toggleBranch());
      byId("ast-expand").addEventListener("click", () => { this.collapsed.clear(); this.render(); });
      byId("ast-reset").addEventListener("click", () => this.reset());
    }

    set(tree, changed, newRun) {
      if (this.tree === tree && this.changed === changed && !newRun) return;
      this.tree = tree;
      this.changed = changed;
      this.index = indexTree(tree);
      if (newRun) this.reset();
      else {
        if (!this.index.has(this.selected)) this.selected = this.nearest(this.selected);
        this.openAncestors(this.selected);
        this.render();
        this.reveal();
      }
    }

    reset() {
      this.scale = 1;
      this.selected = "$";
      this.collapsed.clear();
      if (this.index.size > 80) {
        for (const entry of this.index.values()) {
          if (entry.depth === 4 && entry.children.length) this.collapsed.add(entry.key);
        }
      }
      this.viewport.scrollLeft = this.viewport.scrollTop = 0;
      this.render();
      this.reveal();
    }

    nearest(key) {
      while (key !== "$" && !this.index.has(key)) key = key.slice(0, key.lastIndexOf("."));
      return key;
    }

    hasPath(path) {
      return this.index.has(pathKey(path));
    }

    show(path) {
      const key = this.nearest(pathKey(path));
      this.openAncestors(key);
      this.select(key, true);
    }

    openAncestors(key) {
      for (let parent = this.index.get(key)?.parent; parent; parent = this.index.get(parent).parent) {
        this.collapsed.delete(parent);
      }
    }

    select(key, focus = false) {
      if (!this.index.has(key)) return;
      this.selected = key;
      this.render();
      this.reveal(focus);
    }

    reveal(focus = false) {
      const index = this.layout?.nodes.findIndex(node => node.key === this.selected);
      if (!(index >= 0)) return;
      const node = this.layout.nodes[index];
      const left = (node.x - NODE_WIDTH / 2) * this.scale;
      const right = left + NODE_WIDTH * this.scale;
      const top = node.y * this.scale;
      const bottom = top + NODE_HEIGHT * this.scale;
      if (left < this.viewport.scrollLeft || right > this.viewport.scrollLeft + this.viewport.clientWidth) {
        this.viewport.scrollLeft = Math.max(0, node.x * this.scale - this.viewport.clientWidth / 2);
      }
      if (top < this.viewport.scrollTop || bottom > this.viewport.scrollTop + this.viewport.clientHeight) {
        this.viewport.scrollTop = Math.max(0, top - PADDING);
      }
      if (focus) this.surface.querySelector?.('[data-node-index="' + index + '"]')?.focus({ preventScroll: true });
    }

    zoom(factor) {
      const previous = this.scale;
      this.scale = Math.min(2, Math.max(0.35, this.scale * factor));
      const middleX = this.viewport.clientWidth / 2;
      const middleY = this.viewport.clientHeight / 2;
      const x = (this.viewport.scrollLeft + middleX) / previous * this.scale - middleX;
      const y = (this.viewport.scrollTop + middleY) / previous * this.scale - middleY;
      this.render();
      this.viewport.scrollLeft = Math.max(0, x);
      this.viewport.scrollTop = Math.max(0, y);
    }

    toggleBranch(focus = false) {
      if (!this.index.get(this.selected)?.children.length) return;
      if (this.collapsed.has(this.selected)) this.collapsed.delete(this.selected);
      else this.collapsed.add(this.selected);
      this.render();
      this.reveal(focus);
    }

    navigate(event) {
      const button = event.target.closest?.("[data-node-index]");
      if (!button) return;
      const index = Number(button.dataset.nodeIndex);
      const node = this.layout.nodes[index];
      let target;
      if (event.key === "ArrowDown") target = this.layout.nodes[index + 1]?.key;
      else if (event.key === "ArrowUp") target = this.layout.nodes[index - 1]?.key;
      else if (event.key === "Home") target = "$";
      else if (event.key === "End") target = this.layout.nodes.at(-1)?.key;
      else if (event.key === "ArrowLeft") {
        if (node.children.length && !this.collapsed.has(node.key)) {
          event.preventDefault();
          this.toggleBranch(true);
          return;
        }
        target = node.parent;
      } else if (event.key === "ArrowRight") {
        if (this.collapsed.has(node.key)) {
          event.preventDefault();
          this.toggleBranch(true);
          return;
        }
        target = node.children[0];
      } else return;
      event.preventDefault();
      if (target) this.select(target, true);
    }

    render() {
      this.layout = layoutTree(this.index, this.collapsed);
      const { nodes, width, height } = this.layout;
      const selected = this.index.get(this.selected);
      const branch = this.byId("ast-branch");
      branch.disabled = !selected?.children.length;
      branch.textContent = this.collapsed.has(this.selected) ? "Expand branch" : "Collapse branch";
      this.byId("ast-expand").disabled = !this.collapsed.size;
      this.byId("ast-reset").disabled = !nodes.length;
      this.byId("ast-zoom-in").disabled = !nodes.length || this.scale >= 2;
      this.byId("ast-zoom-out").disabled = !nodes.length || this.scale <= 0.35;
      this.byId("ast-summary").textContent = nodes.length ?
        nodes.length + " of " + this.index.size + " nodes · " + Math.round(this.scale * 100) + "% zoom" : "No AST available for this run.";
      this.byId("ast-inspector").textContent = selected
        ? selected.raw.node + " · " + selected.key + " · " +
          Object.entries(selected.fields).map(([key, value]) => key + " = " + JSON.stringify(value)).join(" · ") +
          (this.changed.has(selected.key) ? " · Changed by optimization" : "")
        : "";
      if (!nodes.length) {
        this.surface.innerHTML = "";
        return;
      }

      const positioned = new Map(nodes.map(node => [node.key, node]));
      const edges = nodes.filter(node => node.parent).map(node => {
        const parent = positioned.get(node.parent);
        const split = (parent.y + NODE_HEIGHT + node.y) / 2;
        return '<path d="M ' + parent.x + ' ' + (parent.y + NODE_HEIGHT) + ' V ' + split +
          ' H ' + node.x + ' V ' + node.y + '"/>';
      }).join("");
      const buttons = nodes.map((node, index) => {
        const [kind, label, note] = displayNode(node);
        const changed = this.changed.has(node.key);
        const selected = node.key === this.selected;
        const collapsed = this.collapsed.has(node.key);
        const name = node.field + ": " + note + " " + label +
          (changed ? ", changed" : "") + (collapsed ? ", branch collapsed" : "");
        return '<button type="button" data-node-index="' + index + '" class="ast-node ast-' + kind +
          (changed ? " ast-changed" : "") + '" style="left:' + (node.x - NODE_WIDTH / 2) + 'px;top:' + node.y +
          'px" aria-label="' + escapeHtml(name) + '" aria-pressed="' + selected + '" tabindex="' + (selected ? 0 : -1) + '">' +
          '<span class="ast-node-field">' + escapeHtml(node.field) + (collapsed ? " · +" + node.children.length : "") +
          (changed ? " · changed" : "") + '</span><strong>' + escapeHtml(label) +
          '</strong><small>' + escapeHtml(note) + '</small></button>';
      }).join("");
      this.surface.innerHTML = '<div class="ast-size" style="width:' + Math.ceil(width * this.scale) +
        'px;height:' + Math.ceil(height * this.scale) + 'px"><div class="ast-chart" style="width:' + width +
        'px;height:' + height + 'px;transform:scale(' + this.scale + ')"><svg class="ast-edges" aria-hidden="true" width="' +
        width + '" height="' + height + '">' + edges + '</svg>' + buttons + '</div></div>';
    }
  }

  window.MiniSQLTree = { AstTree, indexTree, layoutTree, comparisonPaths };
})();
