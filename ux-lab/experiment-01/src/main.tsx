import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";
import Central from "./central/Central";
import FinanceApp from "./finance/FinanceApp";
const financeRoute = location.pathname.match(/^\/e1\/(a|b)\/?$/);
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {financeRoute ? (
      <FinanceApp variant={financeRoute[1] as "a" | "b"} />
    ) : location.pathname.replace(/\/$/, "") === "/d" ? (
      <Central />
    ) : (
      <App />
    )}
  </React.StrictMode>,
);
