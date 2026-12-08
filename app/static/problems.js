// Sorun listesi: üstteki "Sorunlar" düğmesi kayıtları kutucuklar halinde açar (salt okunur).
// Bir kutuya basınca çözüm aynı pencerede açılır; "Listeye dön" ile kutulara dönülür.
const Problems = (() => {
  let records = [];
  const $ = id => document.getElementById(id);
  const fold = s => s.toLocaleLowerCase("tr");
  const steps = r => r.solution.split("\n").filter(l => /^\s*\d{1,2}[.)]\s/.test(l)).length;

  function view(detail) {                       // true: tek kayıt, false: kutular
    $("problems-detail").classList.toggle("hidden", !detail);
    for (const id of ["problems-search", "problems-info", "problems-list"]) $(id).classList.toggle("hidden", detail);
  }

  function show(r) {
    $("problems-detail").replaceChildren(
      el("button", { type: "button", class: "problem-back", onclick: () => view(false) }, "← Listeye dön"),
      el("h3", {}, r.title),
      el("div", { class: "kb-solution" }, r.solution));
    view(true);
    $("problems-detail").scrollTop = 0;
  }

  function render() {
    const q = fold($("problems-search").value.trim());
    const found = records.filter(r => !q || fold(r.title + " " + r.solution).includes(q));
    $("problems-list").replaceChildren(...found.map(r =>
      el("button", { type: "button", class: "problem", onclick: () => show(r) },
        el("b", {}, r.title),
        el("span", {}, steps(r) ? `${steps(r)} adım` : "Çözümü gör"))));
    $("problems-info").textContent = found.length ? `${found.length} kayıt` :
      records.length ? "Aramanıza uyan kayıt yok." : "Henüz kayıtlı sorun yok.";
  }

  async function open() {
    const box = $("problems-dialog");
    $("problems-search").value = "";
    $("problems-list").replaceChildren();
    $("problems-info").textContent = "Yükleniyor…";
    view(false);
    if (!box.open) box.showModal();
    try { records = await api("/api/problems"); render(); }
    catch (e) { $("problems-info").textContent = e.message; }
  }

  function init() {
    $("problems-btn").addEventListener("click", open);
    $("problems-close").addEventListener("click", () => $("problems-dialog").close());
    $("problems-search").addEventListener("input", render);
    $("problems-dialog").addEventListener("click", ev => { if (ev.target === ev.currentTarget) ev.currentTarget.close(); });
  }

  return { init };
})();
Problems.init();
