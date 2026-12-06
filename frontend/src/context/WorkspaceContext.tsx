import React, { createContext, useContext, useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../services/apiClient";
import { useAuth } from "./AuthContext";
import type { Workspace } from "../types/api";

interface WorkspaceContextValue {
  workspaces: Workspace[];
  activeWorkspaceId: string | null;
  activeWorkspace: Workspace | null;
  setActiveWorkspaceId: (id: string | null) => void;
  refetchWorkspaces: () => void;
  isLoading: boolean;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const { user } = useAuth();
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(() =>
    localStorage.getItem("nexus_active_workspace")
  );

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["workspaces", user?.id],
    queryFn: api.listWorkspaces,
    enabled: Boolean(user),
  });

  const workspaces = data?.items ?? [];

  useEffect(() => {
    if (!workspaces.length) {
      if (activeWorkspaceId) setActiveWorkspaceId(null);
      return;
    }
    const exists = workspaces.some((w) => w.id === activeWorkspaceId);
    if (!exists) {
      setActiveWorkspaceId(workspaces[0].id);
    }
  }, [workspaces, activeWorkspaceId]);

  useEffect(() => {
    if (activeWorkspaceId) localStorage.setItem("nexus_active_workspace", activeWorkspaceId);
    else localStorage.removeItem("nexus_active_workspace");
  }, [activeWorkspaceId]);

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? null;

  return (
    <WorkspaceContext.Provider
      value={{
        workspaces,
        activeWorkspaceId,
        activeWorkspace,
        setActiveWorkspaceId,
        refetchWorkspaces: () => {
          void refetch();
        },
        isLoading,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}
