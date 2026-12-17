import { ProjectDetailRoute } from "@/components/project-detail-route";

export function generateStaticParams() {
  return [{ projectId: "__placeholder" }];
}

export default function ProjectDetailPage() {
  return <ProjectDetailRoute />;
}
