// Run after generate_prd_diagrams.py. Requires the web/ dependencies.
const fs = require("node:fs");
const path = require("node:path");
const sharp = require("../web/node_modules/sharp");

const directory = path.join(__dirname, "..", "docs", "prd-assets");
Promise.all(
  fs.readdirSync(directory)
    .filter((name) => name.endsWith(".svg"))
    .map((name) => sharp(path.join(directory, name))
      .resize({ width: 1680 })
      .png()
      .toFile(path.join(directory, name.replace(/\.svg$/, ".png")))),
).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
