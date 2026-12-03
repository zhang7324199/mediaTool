// Native details remain usable without scripts. Older browsers may ignore shared names.
document.addEventListener("toggle", event => {
  const node=event.target;
  if (node.matches?.("details.tab[open]")) {
    node.parentNode.querySelectorAll("details.tab[open]").forEach(other => {
      if (other !== node) other.open=false;
    });
  }
},true);
if (document.querySelector("[data-checking]")) {
  const timer=setInterval(async () => {
    try {
      const response=await fetch("/status",{cache:"no-store"});
      if (response.ok && !(await response.json()).checking) {
        clearInterval(timer); location.reload();
      }
    } catch (_) { /* a manual reload remains available */ }
  },1800);
}
