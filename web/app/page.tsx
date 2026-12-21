import { redirect } from "next/navigation";
import { getMe } from "@/lib/api/server";

export default async function Home() {
  const me = await getMe();
  redirect(me ? "/dashboard" : "/login");
}
