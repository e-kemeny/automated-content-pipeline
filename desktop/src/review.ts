import type { Artifact, JobSnapshot } from './runtime.ts'

export type PlayableArtifact = Artifact & {
    kind: 'shorts' | 'longform'
    duration_seconds: number
}

export function getPlayableArtifacts(
    job: JobSnapshot | null
): PlayableArtifact[] {
    if (!job || job.state !== 'Completed' || !job.processing) {
        return []
    }

    return job.processing.artifacts.filter(
        (artifact): artifact is PlayableArtifact =>
            (artifact.kind === 'shorts' ||
             artifact.kind === 'longform') &&
            typeof artifact.duration_seconds === 'number' &&
            Number.isFinite(artifact.duration_seconds) &&
            artifact.duration_seconds > 0
    )
}
