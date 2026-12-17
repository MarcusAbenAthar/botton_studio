import type { Metadata } from "next";
import { FormatsPage } from "@/features/formats/formats-page";

export const metadata: Metadata = { title: "Formatos" };

export default function FormatsRoute() {
  return <FormatsPage/>;
}
