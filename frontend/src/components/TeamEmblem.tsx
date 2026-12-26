import React from "react";
import { TeamInfo } from "../types/krikbuzz";

interface TeamEmblemProps {
  team: TeamInfo;
  size?: "sm" | "md" | "lg";
}

export const TeamEmblem: React.FC<TeamEmblemProps> = ({ team, size = "md" }) => {
  const sizeClass = size === "sm" ? "team-emblem sm" : size === "lg" ? "team-emblem lg" : "team-emblem";
  const borderStyle = team.color ? { borderColor: team.color } : undefined;

  return (
    <span className={sizeClass} style={borderStyle} aria-hidden="true">
      {team.logoUrl ? (
        <img src={team.logoUrl} alt="" loading="lazy" />
      ) : (
        team.shortName.slice(0, 3).toUpperCase()
      )}
    </span>
  );
};
