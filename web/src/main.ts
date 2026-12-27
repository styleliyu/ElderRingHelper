// Keep these shared controls in the first stylesheet in their original cascade order.
import "./components/entry-icon-fit.css";
import "./search/category-quick.css";
import "./styles.css";
import { createApp } from "./app";
import "./search/mobile-toolbar.css";

const root = document.querySelector<HTMLElement>("#app");
if (!root) throw new Error("missing #app root");

createApp(root);
