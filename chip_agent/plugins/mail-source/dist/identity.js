var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
var identity_exports = {};
__export(identity_exports, {
  detectUserAlias: () => detectUserAlias
});
module.exports = __toCommonJS(identity_exports);
var import_child_process = require("child_process");
let cached = null;
function detectUserAlias() {
  if (cached !== null) return cached;
  let a = "";
  try {
    const upn = (0, import_child_process.execSync)("whoami /upn", { timeout: 5e3, windowsHide: true }).toString().trim();
    if (upn.includes("@")) a = upn.split("@")[0].trim().toLowerCase();
  } catch {
  }
  cached = a;
  return a;
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  detectUserAlias
});
