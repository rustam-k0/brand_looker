import { Editor } from '@tinymce/tinymce-react'
import { useRef } from 'react'

interface RichTextEditorProps {
  content: string | null
  onChange: (content: string) => void
  id?: string
  height?: number
  onFocus?: () => void
}

export default function RichTextEditor({ content, onChange, id, height = 400, onFocus }: RichTextEditorProps) {
  const editorRef = useRef<any>(null)

  return (
    <div className="tinymce-wrapper" style={{ border: 'none', borderRadius: '0', height: '100%' }}>
      <Editor
        id={id}
        apiKey={import.meta.env.VITE_TINYMCE_API_KEY}
        onInit={(evt, editor) => (editorRef.current = editor)}
        onFocus={onFocus}
        value={content || ''}
        onEditorChange={(newContent) => onChange(newContent)}
        init={{
          height: height,
          menubar: false,
          plugins: [
            'advlist', 'autolink', 'lists', 'link', 'image', 'charmap', 'preview',
            'anchor', 'searchreplace', 'visualblocks', 'code', 'fullscreen',
            'insertdatetime', 'media', 'table', 'code', 'help', 'wordcount'
          ],
          toolbar: 'undo redo | blocks | ' +
            'bold italic forecolor | alignleft aligncenter ' +
            'alignright alignjustify | bullist numlist outdent indent | ' +
            'removeformat | help',
          content_style: 'body { font-family:Inter,Helvetica,Arial,sans-serif; font-size:14px; background-color: transparent; color: inherit; }',
          skin: 'oxide-dark',
          content_css: 'dark',
          promotion: false, // hide "Upgrade" button in free tier
        }}
      />
    </div>
  )
}
