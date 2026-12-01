import { notFound } from "next/navigation";
import { proV2PreviewEnabled } from "@/config/product-visibility";
import { WorkPage } from "@/components/pro-v2/work-page";

export default function Page() {
  if (!proV2PreviewEnabled) notFound();
  return <WorkPage />;
}
