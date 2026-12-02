import { useQuery } from "@tanstack/react-query";
import { readCurrentUser } from "@/shared/lib/subscription";
import { getAdminMe } from "./api";

export function useAdminMe() {
  const userId = readCurrentUser()?.id;
  return useQuery({
    queryKey: ["admin-me", userId],
    queryFn: getAdminMe,
    enabled: Boolean(userId),
    staleTime: 5 * 60_000,
    retry: false,
  });
}
