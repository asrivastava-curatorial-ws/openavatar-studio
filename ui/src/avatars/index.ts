import type { PerspectiveCamera, Scene } from "three";
import { fileUrl, type Look } from "../common/protocol";
import type { Avatar } from "./types";

/** Loads any kind of avatar. The drivers are separate files, so a display only fetches the one it needs. */
export async function loadAvatar(look: Look, energy: number, scene: Scene, camera: PerspectiveCamera, node: HTMLElement): Promise<Avatar> {
  switch (look.kind) {
    case "vrm": return (await import("./vrm")).Vrm.load(fileUrl(look.model), energy);
    case "bust": return (await import("./bust")).Bust.load(fileUrl(look.model), energy);
    case "2d": return new (await import("./puppet")).Puppet(look, energy);
    case "robot": return new (await import("./robot")).Robot(look, energy);
    case "photo": {
      if (!look.model.startsWith("asset:") || !look.marks) throw new Error("Choose a photo for this avatar in the Studio.");
      return (await import("./photo")).Photo.load(fileUrl(look.model), fileUrl(look.marks));
    }
    default: return (await import("./human")).Human.load(fileUrl(look.model), look.gender, energy, scene, camera, node);
  }
}
export type { Avatar } from "./types";
