// Render the editable architecture SVG to PNG after running the Python generator.
// Requires the dependencies installed in web/.
const path = require("node:path");
const sharp = require("../web/node_modules/sharp");

const directory = path.join(__dirname, "..", "docs", "architecture-assets");
sharp(path.join(directory, "selleros-architecture.svg"))
  .resize({ width: 2400 })
  .png()
  .toFile(path.join(directory, "selleros-architecture.png"))
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  });
