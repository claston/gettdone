import { Suspense } from "react";
import { E3App } from "@/components/e3/app";
export default function Page() {
  return (
    <Suspense fallback={<p>Carregando documentos…</p>}>
      <E3App />
    </Suspense>
  );
}
