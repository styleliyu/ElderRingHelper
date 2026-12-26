import "./styles.css";
import { createApp } from "./app";
import "./search/mobile-toolbar.css";

const root = document.querySelector<HTMLElement>("#app");
if (!root) throw new Error("missing #app root");

createApp(root);
