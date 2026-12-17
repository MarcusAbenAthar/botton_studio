import type { Metadata } from "next";
import { LibraryPage } from "@/features/library/library-page";

export const metadata: Metadata = { title: "Biblioteca de artes" };

export default function LibraryRoute() {
  return <LibraryPage/>;
}
