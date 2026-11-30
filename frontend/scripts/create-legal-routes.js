const fs = require("node:fs");
const path = require("node:path");

const distDirectory = path.resolve(__dirname, "..", "dist");

const routes = [
  ["privacidade.html", "privacidade", "index.html"],
  ["termos-de-uso.html", "termos-de-uso", "index.html"],
];

for (const [sourceName, routeDirectory, outputName] of routes) {
  const sourcePath = path.join(distDirectory, sourceName);
  if (!fs.existsSync(sourcePath)) {
    throw new Error(`Expo export did not create ${sourceName}`);
  }

  const outputDirectory = path.join(distDirectory, routeDirectory);
  fs.mkdirSync(outputDirectory, { recursive: true });
  fs.copyFileSync(sourcePath, path.join(outputDirectory, outputName));
  console.log(`Created dist/${routeDirectory}/${outputName}`);
}
