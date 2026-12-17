"use client";

import { useEffect, useState } from "react";
import { getHealth } from "@/lib/api";
import type { HealthResponse } from "@/types/api";

type HealthState = { status: "checking" | "online" | "offline"; data?: HealthResponse };

export function useApiHealth(): HealthState {
  const [health, setHealth] = useState<HealthState>({ status: "checking" });
  useEffect(() => {
    let active = true;
    getHealth().then((data) => { if (active) setHealth({ status: "online", data }); })
      .catch(() => { if (active) setHealth({ status: "offline" }); });
    return () => { active = false; };
  }, []);
  return health;
}
