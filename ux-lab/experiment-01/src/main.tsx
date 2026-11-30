import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";
import "./styles.css";
import Central from "./central/Central";
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {location.pathname.replace(/\/$/, "") === "/d" ? <Central /> : <App />}
  </React.StrictMode>,
);
