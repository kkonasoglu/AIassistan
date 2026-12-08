// Sorun listesi: üstteki "Sorunlar" düğmesi, kayıtları soru sormadan okumak için açar (salt okunur).
const Problems = (() => {
  let records = [];
  const $ = id => document.getElementById(id);
  const fold = s => s.toLocaleLowerCase("tr");

  function render() {
    const q = fold($("problems-search").value.trim());
    const found = records.filter(r => !q || fold(r.title + " " + r.solution).includes(q));
    $("problems-list").replaceChildren(...found.map(r =>
      el("details", { class: "problem" }, el("summary", {}, r.title), el("div", { class: "kb-solution" }, r.solution))));
    $("problems-info").textContent = found.length ? `${found.length} kayıt` :
      records.length ? "Aramanıza uyan kayıt yok." : "Henüz kayıtlı sorun yok.";
  }

  async function open() {
    const box = $("problems-dialog");
    $("problems-search").value = "";
    $("problems-list").replaceChildren();
    $("problems-info").textContent = "Yükleniyor…";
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
