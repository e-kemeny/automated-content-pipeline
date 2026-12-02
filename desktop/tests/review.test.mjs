import test from 'node:test'
import assert from 'node:assert/strict'
import { getPlayableArtifacts } from '../src/review.ts'

const kinds = [
    'shorts', 'shorts', 'shorts', 'shorts', 'shorts',
    'longform', 'review', 'analysis'
]

const artifacts = kinds.map((kind, i) => ({
    path: `C:\\jobs\\job-1\\artifact-${i}`,
    kind,
    size_bytes: 10,
    sha256: 'a'.repeat(64),
    duration_seconds: i < 5 ? 15 : i === 5 ? 80 : null
}))

const job = {
    jobId: 'job-1',
    revision: 2,
    state: 'Completed',
    stage: 'Completed',
    startedAt: 1,
    finishedAt: 2,
    progress: { completed: 0, total: 0 },
    error: null,
    processing: {
        workspace: 'C:\\jobs\\job-1',
        mode: 'both',
        artifacts
    }
}

test('completed jobs expose only generated videos', () => {
    assert.deepEqual(getPlayableArtifacts(job), artifacts.slice(0, 6))
})

test('missing jobs expose no playable artifacts', () => {
    assert.deepEqual(getPlayableArtifacts(null), [])
})

test('unfinished and unsuccessful jobs expose no videos', () => {
    for (const state of [
        'Idle', 'Starting', 'Running',
        'Cancelling', 'Cancelled', 'Failed'
    ]) {
        assert.deepEqual(getPlayableArtifacts({ ...job, state }), [])
    }
})

test('diagnostic jobs expose no playable artifacts', () => {
    const { processing, ...diagnostic } = job
    assert.deepEqual(getPlayableArtifacts(diagnostic), [])
})

test('invalid video durations are excluded', () => {
    for (const duration of [null, 0, -1, NaN, Infinity]) {
        const invalid = {
            ...job,
            processing: {
                ...job.processing,
                artifacts: [{
                    ...artifacts[0],
                    duration_seconds: duration
                }]
            }
        }
        assert.deepEqual(getPlayableArtifacts(invalid), [])
    }
})

test('shorts and longform retain their original metadata', () => {
    const videos = getPlayableArtifacts(job)
    assert.equal(videos.filter(a => a.kind === 'shorts').length, 5)
    assert.equal(videos.filter(a => a.kind === 'longform').length, 1)
    assert.equal(videos[5].duration_seconds, 80)
})

test('artifact selection does not mutate the original list', () => {
    const before = JSON.stringify(job)
    getPlayableArtifacts(job)
    assert.equal(JSON.stringify(job), before)
})
