import { CampusIntro } from "../components/campus-intro";
import "./intro.css";
import { MotionSettings } from "../components/experience";
import "@fontsource/poppins/400.css";
import "@fontsource/poppins/500.css";
import "@fontsource/poppins/600.css";
import "@fontsource/poppins/700.css";
import "./style.css";
import "./experience.css";
export const metadata = { title: "ReverseMenu | Campus food" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <MotionSettings />
        <CampusIntro>{children}</CampusIntro>
      </body>
    </html>
  );
}
