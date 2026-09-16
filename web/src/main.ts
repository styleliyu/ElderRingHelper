import "./styles.css";
import { createApp } from "./app";

const root = document.querySelector<HTMLElement>("#app");
if (!root) throw new Error("missing #app root");

createApp(root);
