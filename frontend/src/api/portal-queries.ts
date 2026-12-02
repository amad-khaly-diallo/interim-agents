/** Every read and write of the candidate portal, as TanStack Query hooks. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { usePortalSession } from "../portal/portal-session";
import { unwrap, type Schemas } from "./http";
import { fetchCollection } from "./pagination";
import { portalApi } from "./portal-client";

export type PortalMission = Schemas["PortalMissionRead"];
export type PortalApplication = Schemas["PortalApplicationRead"];
export type PortalApplicationCreate = Schemas["PortalApplicationCreate"];
export type PortalAccess = Schemas["PortalAccessCreated"];
export type PortalSlot = Schemas["PortalSlotRead"];

/** Prefix of the queries that hold personal data: removed as soon as the token changes. */
export const PRIVATE = "private";

export function usePortalMissions() {
  return useQuery({
    queryKey: ["missions"],
    queryFn: ({ signal }) =>
      fetchCollection((page) =>
        unwrap(portalApi.GET("/portal/missions", { params: { query: page }, signal })),
      ),
  });
}

export function useSubmitApplication(callbacks: {
  onSubmitted: (access: PortalAccess) => void;
  onFailed: (error: Error) => void;
}) {
  return useMutation({
    mutationFn: (body: PortalApplicationCreate) =>
      unwrap(portalApi.POST("/portal/applications", { body })),
    onSuccess: callbacks.onSubmitted,
    onError: callbacks.onFailed,
    gcTime: 0, // holds the CV and the token
  });
}

/** `generation` changes with the token: the answer about one token is never shown for another. */
export function usePortalApplication() {
  const { token, generation } = usePortalSession();
  return useQuery({
    queryKey: [PRIVATE, generation, "application"],
    queryFn: ({ signal }) => unwrap(portalApi.GET("/portal/application", { signal })),
    enabled: token !== null,
    staleTime: 0, // no event stream here: refetched when the candidate comes back to the tab
  });
}

export function usePortalSlots() {
  const { generation } = usePortalSession();
  return useQuery({
    queryKey: [PRIVATE, generation, "slots"],
    queryFn: ({ signal }) => unwrap(portalApi.GET("/portal/slots", { signal })),
    staleTime: 0,
  });
}

export function useBookSlot(callbacks: { onBooked: () => void; onFailed: (error: Error) => void }) {
  const queryClient = useQueryClient();
  const { generation } = usePortalSession();
  return useMutation({
    mutationFn: (slotId: number) =>
      unwrap(portalApi.POST("/portal/interviews", { body: { slot_id: slotId } })),
    onSuccess: (interview) => {
      queryClient.setQueryData<PortalApplication>(
        [PRIVATE, generation, "application"],
        (current) => current && { ...current, stage: "booked", can_book: false, interview },
      );
      callbacks.onBooked();
    },
    onError: async (error) => {
      // Slot taken, invitation withdrawn or answer lost: show the current state with the message.
      await queryClient.invalidateQueries({ queryKey: [PRIVATE, generation] });
      callbacks.onFailed(error);
    },
    gcTime: 0,
  });
}
