import { createContext, useContext } from "react";

export const Refs = createContext(null);

export const useRefs = () => useContext(Refs);
