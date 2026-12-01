import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../../design/tokens.css";
import "./styles/base.css";
import { App } from "./App";

const root = document.getElementById("root");
if (!root) throw new Error("#root 요소가 없습니다");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
