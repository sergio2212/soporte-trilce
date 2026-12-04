/* Encabezado compartido para los paneles Trilce. */
window.renderEncabezadoTrilce = function (cabecera, subtitulo) {
  cabecera.innerHTML = `<div class="marca"><div class="marca-icono"><img src="logo-trilce.png" alt="Logo Trilce"></div><div class="marca-texto"><b class="marca-titulo">Soporte técnico</b><span id="sub-marca">Trilce · Reporta un problema</span></div><button id="tema-toggle" class="tema-toggle" type="button" aria-label="Cambiar a modo oscuro" aria-pressed="false"><svg class="tema-luna" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.9 13A9 9 0 0 1 11 3.1 9 9 0 1 0 20.9 13Z"/></svg><svg class="tema-sol" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.42 1.42m11.3 11.3 1.42 1.42M2 12h2m16 0h2M4.93 19.07l-1.42 1.42m11.3-12.72 1.42-1.42"/></svg></button><details id="cuenta-menu" class="cuenta-menu oculto"><summary id="cuenta-avatar" aria-label="Menú de cuenta"><span id="cuenta-iniciales">•</span><svg id="cuenta-flecha" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg></summary><div class="cuenta-panel"><strong id="i-nombre"></strong><small id="i-correo"></small><button id="i-cerrar" type="button"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M10 17v3H4V4h6v3m4 10 5-5-5-5m5 5H9"/></svg>Cerrar sesión</button></div></details></div>`;
  document.getElementById("sub-marca").textContent = subtitulo;
};

window.iniciarEncabezadoTrilce = function (onCerrar) {
  const menu = document.getElementById("cuenta-menu"), avatar = document.getElementById("cuenta-avatar"), boton = document.getElementById("tema-toggle");
  function cerrarMenu() { menu.open = false; }
  function aplicarTema(tema) {
    const oscuro = tema === "dark";
    document.documentElement.dataset.theme = oscuro ? "dark" : "light";
    boton.setAttribute("aria-pressed", String(oscuro));
    boton.setAttribute("aria-label", oscuro ? "Cambiar a modo claro" : "Cambiar a modo oscuro");
    boton.title = boton.getAttribute("aria-label");
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = oscuro ? "#202638" : "#FF4D00";
  }
  aplicarTema(document.documentElement.dataset.theme === "dark" ? "dark" : "light");
  boton.addEventListener("click", () => {
    const tema = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    aplicarTema(tema);
    document.dispatchEvent(new CustomEvent("trilce:cambio-tema", { detail: { tema } }));
  });
  document.addEventListener("click", e => { if (menu.open && !menu.contains(e.target)) cerrarMenu(); });
  document.addEventListener("keydown", e => { if (e.key === "Escape" && menu.open) { cerrarMenu(); avatar.focus(); e.preventDefault(); } });
  document.getElementById("i-cerrar").addEventListener("click", () => { cerrarMenu(); document.dispatchEvent(new CustomEvent("trilce:solicitar-cierre")); });

  function lockBackground(dialog) {
    const html = document.documentElement, body = document.body;
    const app = document.getElementById("app"), menuLateral = document.getElementById("menu"), contenido = document.getElementById("contenido");
    const elements = [html, body, app, menuLateral, contenido, contenido?.querySelector("main")].filter(Boolean);
    const properties = ["position", "top", "left", "right", "width", "paddingRight", "overflow", "overflowX", "overflowY", "touchAction", "overscrollBehavior"];
    const saved = {
      x: window.scrollX || window.pageXOffset || 0, y: window.scrollY || window.pageYOffset || 0,
      body: Object.fromEntries(properties.map(k => [k, body.style[k]])),
      html: Object.fromEntries(["overflow", "overflowX", "overflowY", "touchAction", "overscrollBehavior"].map(k => [k, html.style[k]])),
      nodes: elements.map(el => ({el, x:el.scrollLeft, y:el.scrollTop, inert:el.inert, style:Object.fromEntries(["overflow","overflowX","overflowY","touchAction"].map(k=>[k,el.style[k]]))}))
    };
    const sbw = Math.max(0, window.innerWidth - html.clientWidth);
    html.classList.add("modal-abierto"); body.classList.add("modal-abierto");
    body.style.position="fixed"; body.style.top=`-${saved.y}px`; body.style.left=`-${saved.x}px`; body.style.right="0"; body.style.width="100%"; body.style.paddingRight=sbw ? `${sbw}px` : "";
    if (app) app.inert = true;
    [menuLateral, contenido, contenido?.querySelector("main")].filter(Boolean).forEach(el => { el.style.overflow="hidden"; el.style.touchAction="none"; });
    const stopScroll = e => { if (!dialog.contains(e.target) || dialog.scrollHeight <= dialog.clientHeight) e.preventDefault(); };
    const stopKeys = e => { if (["ArrowUp","ArrowDown","ArrowLeft","ArrowRight","PageUp","PageDown","Home","End"," ","Spacebar"].includes(e.key) && !dialog.contains(e.target)) e.preventDefault(); };
    document.addEventListener("wheel", stopScroll, {capture:true, passive:false});
    document.addEventListener("touchmove", stopScroll, {capture:true, passive:false});
    document.addEventListener("keydown", stopKeys, true);
    return () => {
      document.removeEventListener("wheel", stopScroll, true); document.removeEventListener("touchmove", stopScroll, true); document.removeEventListener("keydown", stopKeys, true);
      html.classList.remove("modal-abierto"); body.classList.remove("modal-abierto");
      for (const k of properties) body.style[k]=saved.body[k];
      for (const k of ["overflow","overflowX","overflowY","touchAction","overscrollBehavior"]) html.style[k]=saved.html[k];
      for (const n of saved.nodes) { n.el.inert=n.inert; for (const k of ["overflow","overflowX","overflowY","touchAction"]) n.el.style[k]=n.style[k]; }
      for (const n of saved.nodes) { n.el.scrollLeft=n.x; n.el.scrollTop=n.y; }
      window.scrollTo(saved.x,saved.y);
    };
  }

  return {
    setTema: aplicarTema,
    setCuenta(usuario, correo) {
      const partes = (usuario.nombre || "").trim().split(/\s+/).filter(Boolean), iniciales = partes.slice(0,2).map(x => [...x][0]).join("").toLocaleUpperCase("es") || "•";
      document.getElementById("i-nombre").textContent = usuario.nombre || "Usuario";
      document.getElementById("i-correo").textContent = correo || usuario.correo || "";
      document.getElementById("cuenta-iniciales").textContent = iniciales; avatar.setAttribute("aria-label", "Menú de cuenta " + iniciales); menu.classList.remove("oculto");
    },
    ocultar() { cerrarMenu(); menu.classList.add("oculto"); document.getElementById("i-nombre").textContent=""; document.getElementById("i-correo").textContent=""; },
    confirmarCierre() {
      if (document.querySelector("dialog.modal-dialog[open]")) return;
      const dialog = document.createElement("dialog"); dialog.className="modal-dialog"; dialog.setAttribute("aria-modal","true"); dialog.setAttribute("aria-labelledby","mcs-titulo"); dialog.setAttribute("aria-describedby","mcs-desc");
      dialog.innerHTML = `<h2 id="mcs-titulo">¿Estás seguro de que quieres cerrar sesión?</h2><p id="mcs-desc">Para acceder nuevamente a tu cuenta, tendrás que iniciar sesión.</p><div class="modal-acciones"><button id="mcs-cancelar" class="secundario" type="button">Cancelar</button><button id="mcs-confirmar" class="principal" type="button">Cerrar sesión</button></div>`;
      document.body.append(dialog); const unlock=lockBackground(dialog); let confirmada=false;
      dialog.addEventListener("close", () => { unlock(); dialog.remove(); if (!confirmada && avatar.getClientRects().length) avatar.focus({preventScroll:true}); });
      dialog.addEventListener("cancel", e => { e.preventDefault(); dialog.close(); });
      dialog.querySelector("#mcs-cancelar").addEventListener("click", () => dialog.close());
      dialog.querySelector("#mcs-confirmar").addEventListener("click", () => { confirmada=true; dialog.close(); onCerrar(); });
      dialog.addEventListener("click", e => { if (e.target === dialog) dialog.close(); });
      dialog.showModal(); dialog.querySelector("#mcs-cancelar").focus({preventScroll:true});
    }
  };
};
