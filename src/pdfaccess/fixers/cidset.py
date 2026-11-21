
import pikepdf

def remove_bad_cidsets(path):
    """Delete the /CIDSet entry from every font description in the PDF at `path`.

    Return how many were removed. The file is saved only when something was removed, so a PDF with no CIDSet
    is left exactly as it was.
    """
    removed = 0                                            
    
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:                            
            if not isinstance(obj, pikepdf.Dictionary):    
                continue
            if obj.get("/Type") != "/FontDescriptor":      
                continue
            if "/CIDSet" not in obj:                       
                continue
            del obj["/CIDSet"]                             
            removed += 1
        if removed:                                        
            pdf.save(path)
    return removed
