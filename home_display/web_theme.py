"""Shared styling for the Home Display management pages."""

WEB_THEME = """:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,sans-serif;color:#e6e9ff;background:#101222;
--muted:#aeb6d6;--accent:#d7b8eb;--line:#c5b5fd29;--glass:#22223be0;
--panel:linear-gradient(145deg,#ffffff13,#ffffff05),var(--glass);
--primary:linear-gradient(145deg,#c181f0,#8a6cff)}
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;min-height:100vh;background:
radial-gradient(ellipse at 7% 2%,#7133a85c,transparent 36%),
radial-gradient(ellipse at 88% 12%,#3443ae4d,transparent 42%),
radial-gradient(ellipse at 80% 98%,#267b8240,transparent 38%),#101222;background-attachment:fixed}
.shell{width:min(1500px,100% - 2rem);margin-inline:auto}
header{background:#151429bf;border-bottom:1px solid var(--line);backdrop-filter:blur(24px)}
.header-inner{display:flex;justify-content:space-between;align-items:center;gap:1rem;min-height:74px}
.brand{color:#e8ecff;font-size:1.25rem;font-weight:750;letter-spacing:-.025em;text-decoration:none}
main{padding-block:clamp(1.25rem,3vw,2.75rem)}
h1{font-size:clamp(1.25rem,2.5vw,1.75rem);letter-spacing:-.035em;margin:0}
a{color:var(--accent)}
button,select,input,textarea{font:inherit;color:inherit;border:1px solid var(--line);border-radius:.55rem;
min-height:40px;padding:.5rem .65rem;background:#24243a}
button{cursor:pointer;background:#ffffff09;box-shadow:inset 0 1px #ffffff0e;font-weight:630}
button:not(:disabled):hover{background:#ffffff18;border-color:#b59cdc}
button:disabled{opacity:.5;cursor:default}
:focus-visible{outline:2px solid #d9b1f5;outline-offset:2px}
#save,#add-widget{background:var(--primary);color:#1d142d;border-color:#d1a7f4;box-shadow:inset 0 1px #fff6}
#save:not(:disabled):hover,#add-widget:not(:disabled):hover{background:linear-gradient(145deg,#d194f5,#9c80ff)}
.toolbar,.button-group,.form-footer{display:flex;align-items:center;flex-wrap:wrap;gap:.55rem}
.toolbar{margin-bottom:.65rem}
label{color:var(--muted)}
.toolbar label,#geometry label,#clock-settings label{display:inline-flex;align-items:center;gap:.4rem;flex-wrap:wrap}
.panel,details{min-width:0;background:var(--panel);border:1px solid var(--line);border-radius:1.1rem;
padding:clamp(.8rem,2vw,1.25rem);box-shadow:inset 0 1px #ffffff13,0 24px 70px #04061454}
.panel h2{font-size:.9rem;margin:0 0 .85rem;color:#e8ecff}
"""
