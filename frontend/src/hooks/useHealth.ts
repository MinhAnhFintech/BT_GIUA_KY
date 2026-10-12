import { useQuery } from "@tanstack/react-query";

import { api, type HealthStatus, type StandardResponse } from "@/lib/api";

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const { data } = await api.get<StandardResponse<HealthStatus>>("/health");
      return data;
    },
    staleTime: 10_000,
  });
}
