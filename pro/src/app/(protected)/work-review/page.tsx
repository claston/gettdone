import { notFound } from "next/navigation";
import { proV2PreviewEnabled } from "@/config/product-visibility";
import { WorkReview } from "@/components/pro-v2/work-review";

export default function Page() {
  if (!proV2PreviewEnabled) notFound();
  return <WorkReview />;
}
