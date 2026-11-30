// Table sorting and VPS filters. No dependencies; the page works without JS.
(function () {
  function cellValue(td) {
    if (td.dataset.v !== undefined) return parseFloat(td.dataset.v);
    return td.textContent.trim().toLowerCase();
  }
  document.querySelectorAll("table.sortable").forEach(function (table) {
    var heads = table.querySelectorAll("thead th");
    heads.forEach(function (th, i) {
      th.tabIndex = 0;
      function sort() {
        var asc = th.getAttribute("aria-sort") !== "ascending";
        heads.forEach(function (h) { h.removeAttribute("aria-sort"); });
        th.setAttribute("aria-sort", asc ? "ascending" : "descending");
        var body = table.tBodies[0];
        var rows = Array.prototype.slice.call(body.rows);
        rows.sort(function (a, b) {
          var x = cellValue(a.cells[i]), y = cellValue(b.cells[i]);
          if (typeof x === "number" && typeof y === "number") return asc ? x - y : y - x;
          return asc ? String(x).localeCompare(String(y)) : String(y).localeCompare(String(x));
        });
        rows.forEach(function (r) { body.appendChild(r); });
      }
      th.addEventListener("click", sort);
      th.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); sort(); } });
    });
  });

  document.querySelectorAll("form.filters").forEach(function (form) {
    var table = document.getElementById(form.dataset.table);
    if (!table) return;
    function apply() {
      var cpu = parseFloat(form.cpu.value) || 0;
      var ram = parseFloat(form.ram.value) || 0;
      var max = parseFloat(form.price.value) || Infinity;
      var showSold = form.soldout.checked;
      var on = {};
      form.querySelectorAll("input[name=provider]").forEach(function (c) { on[c.value] = c.checked; });
      Array.prototype.forEach.call(table.tBodies[0].rows, function (r) {
        var d = r.dataset;
        var ok = parseFloat(d.cpu) >= cpu && parseFloat(d.ram) >= ram && parseFloat(d.price) <= max &&
                 on[d.provider] && (showSold || d.avail === "1");
        r.hidden = !ok;
      });
    }
    form.addEventListener("input", apply);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
  });
})();
