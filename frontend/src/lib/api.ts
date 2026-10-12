import axios from "axios";

export const api = axios.create({
  baseURL: process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000/api/v1",
  timeout: 15_000,
});

/** Khớp với app/schemas/common.py::StandardResponse ở backend */
export interface StandardResponse<T> {
  success: boolean;
  message: string;
  data: T | null;
}

export interface HealthStatus {
  api: string;
  database: string;
  tables: string[];
}
