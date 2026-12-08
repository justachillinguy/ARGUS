import { useEffect, useState, type ImgHTMLAttributes } from 'react'
import { fetchUploadedMedia } from '../lib/api'

type Props = ImgHTMLAttributes<HTMLImageElement> & { source: string }

/** Loads local private uploads with an Authorization header, never a URL token. */
export function AuthenticatedImage({ source, ...imageProps }: Props) {
  const [objectUrl, setObjectUrl] = useState('')
  const isPrivateUpload = source.startsWith('upload://') || source.startsWith('/api/v1/media/')

  useEffect(() => {
    if (!isPrivateUpload) {
      setObjectUrl('')
      return
    }
    const controller = new AbortController()
    let createdUrl = ''
    setObjectUrl('')
    fetchUploadedMedia(source, controller.signal)
      .then((blob) => {
        if (controller.signal.aborted) return
        createdUrl = URL.createObjectURL(blob)
        setObjectUrl(createdUrl)
      })
      .catch(() => {
        if (!controller.signal.aborted) setObjectUrl('')
      })
    return () => {
      controller.abort()
      if (createdUrl) URL.revokeObjectURL(createdUrl)
    }
  }, [source, isPrivateUpload])

  const resolvedSource = isPrivateUpload ? objectUrl : source
  return <img {...imageProps} src={resolvedSource || undefined} />
}
