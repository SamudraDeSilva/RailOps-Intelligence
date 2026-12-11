try { document.documentElement.dataset.theme = localStorage.getItem("oi_theme") === "dark" ? "dark" : "light"; } catch { document.documentElement.dataset.theme = "light"; }

try { document.documentElement.dataset.themeStyle = localStorage.getItem('railops_theme_style') === 'rail' ? 'rail' : 'default'; } catch { document.documentElement.dataset.themeStyle = 'default'; }
