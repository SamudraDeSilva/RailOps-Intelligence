try { document.documentElement.dataset.theme = localStorage.getItem("oi_theme") === "dark" ? "dark" : "light"; } catch { document.documentElement.dataset.theme = "light"; }
