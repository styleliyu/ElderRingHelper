// Keep these shared controls in the first stylesheet in their original cascade order.
import "./components/entry-icon-fit.css";
import "./search/category-quick.css";
import "./styles.css";
import { createApp } from "./app";
import "./search/mobile-toolbar.css";

// Share these small stylesheets in the shell while their scripts load on demand.
import "./crafting-list.css";
import "./dataset-comparison/style.css";
import "./entry-detail/reader.css";
import "./topics/collection-progress.css";
import "./home/collection-resume.css";
import "./home/reading-pairs.css";
import "./topics/collection-journal.css";
import "./mod-mechanics-directory.css";
import "./mod-mechanics.css";
import "./mod-reading-picker.css";
import "./mod-mechanic-pair.css";
import "./entry-detail/mod-rules.css";
import "./mod-changes.css";
import "./mod-replacement-index.css";
import "./integrations/chat.css";
import "./search/multi-icon.css";

const root = document.querySelector<HTMLElement>("#app");
if (!root) throw new Error("missing #app root");

createApp(root);
