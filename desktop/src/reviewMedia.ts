import { invoke, isTauri } from '@tauri-apps/api/core'

export interface ReviewMediaReference {
 jobId: string
 artifactIndex: number
 url: string
 mimeType: 'video/mp4'
}
type Transport = (command:string,args:Record<string,unknown>)=>Promise<unknown>
export function parseReviewMediaReference(value:unknown, jobId:string, artifactIndex:number):ReviewMediaReference {
 if (!value || typeof value!=='object') throw new Error('Invalid media reference')
 const r=value as Record<string,unknown>
 if (Object.keys(r).length!==4 || r.jobId!==jobId || r.artifactIndex!==artifactIndex ||
     r.mimeType!=='video/mp4' || typeof r.url!=='string' || !r.url.startsWith(`http://review-media.localhost/${jobId}-`) || !/^http:\/\/review-media\.localhost\/[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+$/.test(r.url)) {
  throw new Error('Invalid media reference')
 }
 return {jobId,artifactIndex,url:r.url,mimeType:'video/mp4'}
}
// Index refers to the original native artifact list, not the filtered playable list.
// This is a request for authorization, never authority supplied by React.
export async function requestReviewMedia(jobId:string,artifactIndex:number,native=isTauri(),transport:Transport=invoke):Promise<ReviewMediaReference|null> {
 if (!native) return null
 if (!jobId || !Number.isSafeInteger(artifactIndex) || artifactIndex<0) throw new Error('Invalid artifact reference')
 return parseReviewMediaReference(await transport('authorize_review_media',{jobId,artifactIndex}),jobId,artifactIndex)
}
