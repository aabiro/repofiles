(() => {
  "use strict";
  const pick = (selector, root = document) => root.querySelector(selector);
  const all = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const byId = (id) => document.getElementById(id);
  const pages = all("article");
  const titleOf = (page) => page.getAttribute("aria-label");
  const sidebar = byId("sidebar");
  const rail = byId("contents");
  const shade = pick(".shade");
  const menu = byId("menu");
  const bar = pick(".bar");
  const main = byId("content");
  const search = byId("search");
  const query = byId("query");
  const hits = byId("hits");
  const results = byId("results");
  const filter = byId("filter");
  const notice = pick(".feedback");
  const narrow = matchMedia("(max-width:880px)");
  let current, items = [], highlight = -1, toastTimer, returnTo;
  function theme(value) {
    document.documentElement.dataset.theme = value;
    const label = value === "dark" ? "Switch to light theme" : "Switch to dark theme";
    byId("theme").setAttribute("aria-label", label);
    byId("theme").title = label;
  }
  theme(matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  byId("theme").onclick = () => theme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
  function drawer(open) {
    if (open) returnTo = document.activeElement;
    document.body.classList.toggle("open", open);
    shade.hidden = !open;
    main.inert = open;
    bar.inert = open;
    menu.setAttribute("aria-expanded", String(open));
    if (open) {
      sidebar.setAttribute("role","dialog");
      sidebar.setAttribute("aria-label","Chapter navigation");
      sidebar.setAttribute("aria-modal","true");
      byId("close-menu").focus();
    } else {
      sidebar.removeAttribute("role");
      sidebar.removeAttribute("aria-modal");
      sidebar.removeAttribute("aria-label");
      if (returnTo && returnTo.isConnected) returnTo.focus({preventScroll:true});
      returnTo = null;
    }
  }
  const drawerIsOpen = () => document.body.classList.contains("open");
  menu.onclick = () => drawer(true);
  shade.onclick = byId("close-menu").onclick = () => drawer(false);
  narrow.addEventListener("change", () => { if (drawerIsOpen()) drawer(false); });
  function inform(msg) {
    clearTimeout(toastTimer);
    notice.textContent = msg;
    notice.hidden = false;
    toastTimer = setTimeout(() => { notice.hidden = true; },2600);
  }
  // Copy only the command or example. Never run it.
  for (const pre of all("article pre")) {
    const code = pick("code",pre);
    const controls = pre.closest(".install") || pre.previousElementSibling;
    const button = byId("copy-button").content.firstElementChild.cloneNode(true);
    controls.append(button);
    button.onclick = async () => {
      const source = code.textContent.replace(/\n$/, "");
      try {
        await navigator.clipboard.writeText(source);
        inform("Copied to clipboard");
      } catch {
        const range = document.createRange();
        range.selectNodeContents(code);
        const selected = window.getSelection();
        selected.removeAllRanges();
        selected.addRange(range);
        inform("Selected. Use your device’s Copy command.");
      }
    };
  }
  const commands = {
    uv:["uv tool install repofiles","Install a standalone command with uv."],
    pipx:["pipx install repofiles","Install a standalone command with pipx."],
    pip:["python -m pip install repofiles","Activate a virtual environment before using pip."]
  };
  let installer = "uv";
  function install() {
    const [cmd,hint] = commands[installer];
    for (const button of all("[data-tool]")) button.setAttribute("aria-pressed",String(button.dataset.tool === installer));
    byId("install-command").textContent = cmd + (byId("pin").checked ? "==0.5.0" : "");
    byId("install-help").textContent = hint;
  }
  for (const button of all("[data-tool]")) button.onclick = () => { installer=button.dataset.tool; install(); };
  byId("pin").onchange = install;
  install();

  const phrase = (node) => node.textContent.replace(/\s+/g," ").trim();
  const rows = all("#settings tbody tr");
  function filterSettings() {
    const term = filter.value.trim().toLowerCase();
    let total = 0;
    for (const row of rows) {
      row.hidden = !phrase(row).toLowerCase().includes(term);
      if (!row.hidden) total++;
    }
    for (const box of all("#settings .tablebox")) box.hidden = !pick("tbody tr:not([hidden])",box);
    let group = null;
    for (const node of Array.from(byId("settings").children).reverse()) {
      if (node.classList.contains("filter")) break;
      if (node.classList.contains("tablebox") && !node.hidden) group = true;
      if (node.matches("h2,h3")) {
        node.hidden = !!term && !group;
        group = null;
      } else if (!node.classList.contains("tablebox")) node.hidden = !!term;
    }
    byId("count").textContent = term ? (total ? total+(total===1 ? " matching row" : " matching rows") : "No matches. Try a shorter term.") : rows.length+" rows";
    if (current === byId("settings")) buildToc();
  }
  filter.oninput = filterSettings;
  filterSettings();

  function highlightSection() {
    if (!items.length) return;
    let closest = items[0];
    for (const pair of items) {
      if (pair.h.getBoundingClientRect().top <= bar.offsetHeight+55) closest = pair;
    }
    if (window.scrollY>0 && window.scrollY+window.innerHeight>=document.documentElement.scrollHeight-3) closest=items[items.length-1];
    for (const pair of items) {
      if (pair===closest) pair.a.setAttribute("aria-current","location");
      else pair.a.removeAttribute("aria-current");
    }
  }
  function buildToc() {
    rail.replaceChildren();
    items = [];
    const top = document.createElement("a");
    top.href="#"+current.id;
    top.textContent=titleOf(current);
    rail.append(top);
    items.push({h:current,a:top});
    for (const h of all("h2:not([hidden]),h3:not([hidden])",current)) {
      const link = document.createElement("a");
      link.href = "#"+h.id;
      link.textContent = phrase(h);
      if (h.tagName==="H3") link.className="sub";
      rail.append(link);
      items.push({h,a:link});
    }
    rail.parentElement.scrollTop=0;
    pick(".rail-help").hidden = current.id==="trouble";
    highlightSection();
  }
  function chapterButton(id,destination) {
    const link=byId(id);
    link.hidden=!destination;
    if (destination) {
      link.href="#"+destination.id;
      pick("b",link).textContent=titleOf(destination);
    }
  }
  function show(moveFocus) {
    if (drawerIsOpen()) drawer(false);
    const id = location.hash.slice(1);
    let target = id ? byId(id) : null;
    if (!target || !target.closest("article")) target=pages[0];
    current = target.closest("article");
    if (current.id==="settings" && filter.value) {
      filter.value="";
      filterSettings();
    }
    for (const page of pages) page.hidden = page !== current;
    const title=titleOf(current);
    document.title=title+" · repofiles 0.5.0";
    byId("part").textContent=current.dataset.group;
    byId("topic").textContent=title;
    for (const link of all("#chapters a")) {
      if (link.hash==="#"+current.id) link.setAttribute("aria-current","page");
      else link.removeAttribute("aria-current");
    }
    const selected=pick("#chapters [aria-current]");
    if (selected && !narrow.matches) {
      const bounds=selected.getBoundingClientRect();
      if (bounds.top < bar.offsetHeight || bounds.bottom > innerHeight)
        sidebar.scrollTop += bounds.top - innerHeight/2;
    }
    const index=pages.indexOf(current);
    chapterButton("prev",pages[index-1]);
    chapterButton("next",pages[index+1]);
    buildToc();
    const atTop=target===current || target.tagName==="H1";
    if (moveFocus) {
      const focus=atTop ? pick("h1",current):target;
      focus.setAttribute("tabindex","-1");
      focus.focus({preventScroll:true});
    }
    if (atTop) window.scrollTo(0,0);
    else target.scrollIntoView({block:"start"});
    highlightSection();
  }
  window.addEventListener("hashchange",()=>show(true));
  window.addEventListener("scroll",highlightSection,{passive:true});
  document.addEventListener("click",e=>{
    const a=e.target.closest('a[href^="#"]');
    if (!a || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    if (a.classList.contains("skip")) {
      e.preventDefault();
      main.focus();
      return;
    }
    if (search.open) search.close();
    if (drawerIsOpen()) drawer(false);
    if (location.hash===a.hash) { e.preventDefault(); show(true); }
  });

  const entries=[];
  const viewer=byId("viewer");
  for (const image of all("#arbiter a > img")) {
    image.parentElement.setAttribute("aria-haspopup","dialog");
    image.parentElement.onclick=(event)=>{
      event.preventDefault();
      byId("example").src=image.src;
      byId("example").alt=image.alt;
      byId("caption").textContent=image.alt;
      viewer.showModal();
      viewer.scrollTop=0;
    };
  }
  byId("close-viewer").onclick=()=>viewer.close();
  for (const page of pages) {
    let entry;
    for (const block of page.children) {
      if (!entry || block.matches("h2,h3")) {
        entry={id:entry ? block.id : page.id, title:entry ? titleOf(page)+" / "+phrase(block) : titleOf(page), body:"", group:page.dataset.group};
        entries.push(entry);
      } else if (block.classList.contains("tablebox")) {
        for (const row of all("tbody tr",block)) {
          const words=all("td",row).map(phrase).join(" ");
          entry.body+=" "+words;
          if (page.id==="settings")
            entries.push({id:entry.id,title:"Settings / "+phrase(pick("td",row)),body:words,group:"Reference"});
        }
      } else if (!block.classList.contains("filter")) entry.body+=" "+phrase(block);
    }
  }
  function choose(n) {
    const lines=all("a",results);
    if (!lines.length) return;
    highlight=(n+lines.length)%lines.length;
    lines.forEach((a,i)=>a.classList.toggle("chosen",i===highlight));
    lines[highlight].scrollIntoView({block:"nearest"});
  }
  function lookup() {
    const needle=query.value.toLowerCase().trim();
    const terms=needle.split(/\s+/);
    const matches=[];
    const defaults=["start","profiles","instructions","arbiter","settings","trouble"];
    for (const entry of entries) {
      const t=entry.title.toLowerCase();
      const raw=(t+" "+entry.body).toLowerCase();
      if (!needle ? !defaults.includes(entry.id) : !terms.every(q=>raw.includes(q))) continue;
      const order=needle ? (t===needle ? 1000 : t.includes(needle) ? 200 : 0)+terms.filter(q=>t.includes(q)).length*20+(raw.includes(needle)?10:0) : 0;
      matches.push({entry,order});
    }
    matches.sort((a,b)=>b.order-a.order);
    hits.textContent=!needle ? "Jump to a guide" : !matches.length ? "No matches. Try another word." : matches.length>30 ? "First 30 of "+matches.length+" results" : matches.length+" result"+(matches.length===1 ? "" : "s");
    results.replaceChildren();
    for (const {entry} of matches.slice(0,30)) {
      const link=document.createElement("a");
      link.className="result";
      link.href="#"+entry.id;
      const heading=document.createElement("b");
      heading.textContent=entry.title;
      const excerpt=document.createElement("span");
      const body=entry.body.trim();
      const pos=needle ? Math.max(0,body.toLowerCase().indexOf(terms[0])-32) : 0;
      excerpt.textContent=needle && body ? (pos ? "…":"")+body.slice(pos,pos+105)+(body.length>pos+105 ? "…" : "") : entry.group;
      link.append(heading,excerpt);
      results.append(link);
    }
    results.scrollTop=0;
    highlight=-1;
    choose(0);
  }
  function startSearch() {
    if (drawerIsOpen()) drawer(false);
    if (!search.open) search.showModal();
    query.value="";
    lookup();
    query.focus();
  }
  byId("open-search").onclick=startSearch;
  byId("close-search").onclick=()=>search.close();
  search.addEventListener("click",event=>{
    if (event.target!==search) return;
    const rect=search.getBoundingClientRect();
    if (event.clientX<rect.x || event.clientX>rect.right || event.clientY<rect.y || event.clientY>rect.bottom) search.close();
  });
  query.oninput=lookup;
  query.addEventListener("keydown",event=>{
    if (event.isComposing) return;
    if (event.key==="Escape") {
      event.preventDefault();
      search.close();
      return;
    }
    if (event.key==="ArrowDown" || event.key==="ArrowUp") {
      event.preventDefault();
      choose(highlight+(event.key==="ArrowDown" ? 1 : -1));
    }
    if (event.key==="Enter") {
      event.preventDefault();
      const one=pick(".chosen",results);
      if (one) one.click();
    }
  });
  document.addEventListener("keydown",event=>{
    if (event.isComposing || event.defaultPrevented) return;
    if (drawerIsOpen()) {
      if (event.key==="Escape") drawer(false);
      if (event.key==="Tab") {
        const links=all("button,a",sidebar);
        if (event.shiftKey && document.activeElement===links[0]) {event.preventDefault();links[links.length-1].focus();}
        if (!event.shiftKey && document.activeElement===links[links.length-1]) {event.preventDefault();links[0].focus();}
      }
      return;
    }
    if (search.open || viewer.open || event.target.closest("input,textarea,[contenteditable]")) return;
    if ((event.key==="/" && !event.ctrlKey && !event.metaKey && !event.altKey) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase()==="k")) {
      event.preventDefault();
      startSearch();
    }
  });
  document.documentElement.classList.add("js");
  if ("scrollRestoration" in history) history.scrollRestoration="manual";
  show(false);
  window.addEventListener("load",()=>{
    if (location.hash && byId(location.hash.slice(1))?.closest("article")) show(false);
  },{once:true});
})();
