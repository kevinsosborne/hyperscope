import { create } from "zustand";
import type { Facility } from "./api";

type StoreState = {
  year: number;
  setYear: (year: number) => void;
  playing: boolean;
  setPlaying: (p: boolean) => void;
  selectedFacilityId: number | null;
  setSelectedFacilityId: (id: number | null) => void;
  facilities: Facility[];
  setFacilities: (f: Facility[]) => void;
  operatorFilter: string | null;
  setOperatorFilter: (op: string | null) => void;
  countyFilter: string | null;
  setCountyFilter: (c: string | null) => void;
  suitabilityClick: { lat: number; lng: number } | null;
  setSuitabilityClick: (c: { lat: number; lng: number } | null) => void;
};

export const useHyperscope = create<StoreState>((set) => ({
  year: 2026,
  setYear: (year) => set({ year }),
  playing: false,
  setPlaying: (playing) => set({ playing }),
  selectedFacilityId: null,
  setSelectedFacilityId: (selectedFacilityId) => set({ selectedFacilityId }),
  facilities: [],
  setFacilities: (facilities) => set({ facilities }),
  operatorFilter: null,
  setOperatorFilter: (operatorFilter) => set({ operatorFilter }),
  countyFilter: null,
  setCountyFilter: (countyFilter) => set({ countyFilter }),
  suitabilityClick: null,
  setSuitabilityClick: (suitabilityClick) => set({ suitabilityClick }),
}));
