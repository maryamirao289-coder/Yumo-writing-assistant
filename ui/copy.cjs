for (const f of ["index.html", "style.css"])
  require("fs").copyFileSync("ui/" + f, "web/" + f);
